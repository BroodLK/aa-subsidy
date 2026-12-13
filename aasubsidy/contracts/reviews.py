from collections.abc import Iterable
from datetime import datetime

from allianceauth.eveonline.models import EveCharacter
from corptools.models import CorporateContract
from django.db.models import Q
from eveuniverse.models import EveEntity

from ..models import CorporateContractSubsidy, SubsidyConfig
from ..tasks import _effective_corporation_id
from .filters import apply_contract_exclusions
from .matching import get_or_match_contracts
from .pricing import get_active_pricing_config, get_fitting_pricing_map


def _bulk_display_issuer_names(entity_names: Iterable[str]) -> dict[str, str]:
    names = list(set(entity_names))
    entities = EveEntity.objects.filter(name__in=names).values("name", "id")
    entity_map = {e["name"]: e for e in entities}

    chars = EveCharacter.objects.filter(
        character_id__in={e["id"] for e in entities}
    ).select_related("character_ownership__user__profile__main_character")
    char_map = {char.character_id: char for char in chars}

    results = {}
    for name in names:
        ent = entity_map.get(name)
        if not ent:
            results[name] = name
            continue
        char = char_map.get(ent["id"])
        if not char or not getattr(char, "character_ownership", None):
            results[name] = name
            continue
        main_char = char.character_ownership.user.profile.main_character
        main_name = getattr(main_char, "character_name", None)
        results[name] = (
            f"{main_name} ({name})" if main_name and main_name != name else name
        )
    return results


def _match_source_label(source: str) -> str:
    return {
        "auto": "Auto",
        "learned_rule": "Rule",
        "forced": "Forced",
        "manual_accept": "One-off",
    }.get(source, source.replace("_", " ").title())


def reviewable_contracts(
    start: datetime | None, end: datetime, corporation_id: int | None = None,
    pending_before: datetime | None = None,
):
    cfg_model = SubsidyConfig.active()
    cfg = get_active_pricing_config()
    if corporation_id is None:
        corporation_id = cfg.get("corporation_id")
    corporation_id = _effective_corporation_id(corporation_id)

    base_subsidies = CorporateContractSubsidy.objects.select_related(
        "contract__issuer_name",
        "contract__start_location_name",
        "contract",
        "forced_fitting",
    ).filter(
        contract__date_issued__lte=end,
        paid=False,
    )
    if start is not None:
        base_subsidies = base_subsidies.filter(contract__date_issued__gte=start)
    if pending_before is not None:
        base_subsidies = base_subsidies.filter(
            Q(contract__date_issued__gte=pending_before) | Q(review_status=0)
        )
    if corporation_id is not None:
        base_subsidies = base_subsidies.filter(
            contract__corporation__corporation__corporation_id=corporation_id
        )

    base_contracts = CorporateContract.objects.filter(
        pk__in=base_subsidies.values("contract_id"),
    )
    if corporation_id is not None:
        base_contracts = base_contracts.filter(
            corporation__corporation__corporation_id=corporation_id
        )
    base_contracts = apply_contract_exclusions(base_contracts, cfg_model)
    return base_contracts


def reviewer_table(
    start: datetime | None, end: datetime, corporation_id: int | None = None,
    pending_before: datetime | None = None,
):
    cfg_model = SubsidyConfig.active()
    base_contracts = reviewable_contracts(start, end, corporation_id, pending_before)

    contracts = list(
        base_contracts.select_related(
            "issuer_name", "start_location_name__system", "aasubsidy_meta"
        )
        .order_by("-date_issued")
        .values(
            "pk",
            "contract_id",
            "date_issued",
            "price",
            "status",
            "title",
            "issuer_name__name",
            "start_location_name__location_name",
            "start_location_name__system__name",
            "aasubsidy_meta__review_status",
            "aasubsidy_meta__subsidy_amount",
            "aasubsidy_meta__reason",
            "aasubsidy_meta__paid",
        )
        .distinct()
    )

    issuer_names = [contract["issuer_name__name"] for contract in contracts]
    display_name_map = _bulk_display_issuer_names(issuer_names)

    # Calculate and persist doctrine matches for all contracts before rendering
    # This ensures the doctrine column is populated on initial page load
    # IMPORTANT: Use get_or_match_contracts to respect forced matches and avoid recalculating

    # CRITICAL: Convert PKs to integers (Django .values() returns strings)
    contract_pks = [int(contract["pk"]) for contract in contracts]

    # Load existing matches or calculate new ones (respects forced matches)
    if contract_pks:
        match_map = get_or_match_contracts(contract_pks, persist=True, refresh=False)
    else:
        match_map = {}
    pricing_fit_ids = {
        int(
            result.matched_fitting_id
            or (result.evidence or {}).get("selected_fit_id")
            or 0
        )
        for result in match_map.values()
        if result.matched_fitting_id or (result.evidence or {}).get("selected_fit_id")
    }
    all_fittings_info = get_fitting_pricing_map(pricing_fit_ids)

    rows = []
    for contract in contracts:
        # CRITICAL: Convert to int for lookup
        contract_pk = int(contract["pk"])
        result = match_map.get(contract_pk)

        contract_price = float(contract["price"] or 0.0)
        review_status = {1: "Approved", -1: "Rejected"}.get(
            contract["aasubsidy_meta__review_status"], "Pending"
        )

        evidence = result.evidence if result else {}
        selected_fit_id = result.matched_fitting_id if result else None
        pricing_fit_id = selected_fit_id or evidence.get("selected_fit_id")
        pricing = evidence.get("pricing") or {}
        basis_val = float(pricing.get("basis_isk") or 0.0)
        suggested = float(pricing.get("suggested_subsidy") or 0.0)
        if (
            pricing_fit_id
            and (basis_val <= 0 or suggested <= 0)
            and pricing_fit_id in all_fittings_info
        ):
            info = all_fittings_info[int(pricing_fit_id)]
            basis_val = float(info["basis_total"] or 0.0)
            suggested = float(info["suggested"] or 0.0)

        match_source = result.match_source if result else "auto"
        source_label = _match_source_label(match_source)
        warning_count = len(result.warnings) if result else 0
        hard_failure_count = len(result.hard_failures) if result else 0
        selected_name = (
            result.matched_fitting_name
            if result and result.matched_fitting_name
            else evidence.get("selected_fit_name")
        )
        if (
            not selected_name
            and pricing_fit_id
            and int(pricing_fit_id) in all_fittings_info
        ):
            selected_name = all_fittings_info[int(pricing_fit_id)].get("name")
        selected_name = selected_name or "No Match"

        # Simplified doctrine display
        score = float(result.score or 0) if result else 0
        close_match_threshold = float(cfg_model.close_match_threshold or 70.0)
        show_close_matches = bool(getattr(cfg_model, "show_close_matches", True))
        is_manual_accept = bool(result and result.match_source == "manual_accept")
        is_forced = bool(result and result.match_source == "forced")
        is_learned_rule = bool(result and result.match_source == "learned_rule")
        is_already_reviewed = bool(contract["aasubsidy_meta__review_status"] in (1, -1))
        is_ambiguous = bool(
            result
            and any(issue.get("code") == "ambiguous_match" for issue in result.warnings)
        )

        # Skip contracts that do not belong on the review board
        if not (
            is_forced
            or is_manual_accept
            or is_learned_rule
            or is_already_reviewed
            or is_ambiguous
        ):
            if selected_name == "No Match" or not result:
                continue
            if score < close_match_threshold:
                continue
            if not show_close_matches and score < 100.0:
                continue
        if not result or selected_name == "No Match":
            doctrine_html = '<div class="text-muted">No Match</div>'
        elif is_manual_accept:
            doctrine_html = (
                f'<div class="text-success">Accepted once: {selected_name}</div>'
            )
        elif is_forced:
            doctrine_html = f"<div>{selected_name}</div>"
        elif is_ambiguous:
            doctrine_html = (
                f'<div class="text-warning">Ambiguous: {selected_name}</div>'
            )
        elif result.match_status == "needs_review":
            doctrine_html = (
                f'<div class="text-warning">Needs review: {selected_name}</div>'
            )
        elif score >= 100.0:
            # Perfect match - just show the name
            doctrine_html = f"<div>{selected_name}</div>"
        elif score >= close_match_threshold:
            # Close match - show as "Close match to X"
            doctrine_html = (
                f'<div class="text-warning">Close match to {selected_name}</div>'
            )
        else:
            # Lower score match - show with score
            doctrine_html = (
                f'<div class="text-warning">{selected_name} ({score:.0f}%)</div>'
            )

        pct_jita = (
            round((contract_price / basis_val) * 100, 2)
            if (basis_val > 0 and contract_price > 0)
            else 0.0
        )
        prefill_subsidy = (
            float(contract["aasubsidy_meta__subsidy_amount"] or 0.0) or suggested
        )
        station_val = (
            contract["start_location_name__location_name"]
            or contract["start_location_name__system__name"]
            or "Unknown"
        )
        issuer_display = display_name_map.get(
            contract["issuer_name__name"], contract["issuer_name__name"]
        )

        rows.append(
            {
                "id": contract["contract_id"],
                "issuer": issuer_display,
                "date_issued": contract["date_issued"],
                "price_listed": int(contract_price),
                "pct_jita": pct_jita,
                "status": contract["status"],
                "title": contract["title"] or "",
                "station": station_val,
                "doctrine": doctrine_html,
                "review_status": review_status,
                "subsidy_amount": prefill_subsidy,
                "reason": contract["aasubsidy_meta__reason"] or "",
                "status_num": (
                    1
                    if review_status == "Approved"
                    else (-1 if review_status == "Rejected" else 0)
                ),
                "paid": contract["aasubsidy_meta__paid"],
                "basis_isk": round(basis_val, 2),
                "suggested_subsidy": round(suggested, 2),
                "match_score": float(result.score) if result else 0.0,
                "match_source": source_label,
                "match_status": (
                    result.match_status.replace("_", " ").title()
                    if result
                    else "Rejected"
                ),
                "warning_count": warning_count,
                "hard_failure_count": hard_failure_count,
            }
        )
    return rows
