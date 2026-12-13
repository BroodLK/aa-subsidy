from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from allianceauth.eveonline.models import EveCorporationInfo
from corptools.models import CorporateContract, CorporationAudit, EveName
from django.template import Context, Engine
from django.template.loader import get_template
from django.test import RequestFactory, TestCase
from django.utils import timezone

from aasubsidy.contracts.reviews import reviewable_contracts, reviewer_table
from aasubsidy.contracts.view import ReviewerView
from aasubsidy.models import CorporateContractSubsidy, SubsidyConfig


class ReviewPageTests(TestCase):
    def test_rollover_notice_distinguishes_expanded_view_from_warning(self):
        source = get_template("contracts/review.html").template.source
        notice = source[source.index("  {% if show_all_unresolved %}"):source.index('\n  <div class="card mb-4">')]
        template = Engine.get_default().from_string("{% load i18n %}" + notice)
        expanded = template.render(Context({"show_all_unresolved": True, "has_older_unpaid": False}))
        self.assertIn("alert-info", expanded)
        self.assertIn("Go back to current contracts", expanded)
        self.assertNotIn("older contracts", expanded)
        self.assertNotIn("pending unpaid reviews older", expanded)
        current = template.render(Context({"show_all_unresolved": False, "has_older_unpaid": False}))
        self.assertNotIn("alert", current)
        warning = template.render(Context({"show_all_unresolved": False, "has_older_unpaid": True}))
        self.assertIn("alert-warning", warning)
        self.assertIn("pending unpaid reviews older", warning)

    def setUp(self):
        self.now = timezone.now()
        corp = EveCorporationInfo.objects.create(
            corporation_id=10001, corporation_name="Test Corp",
            corporation_ticker="TEST", member_count=10,
        )
        self.audit = CorporationAudit.objects.create(corporation=corp)
        self.name = EveName.objects.create(eve_id=90001, name="Pilot", category="character")
        location_model = CorporateContract._meta.get_field("start_location_name").related_model
        self.location = location_model.objects.create(location_id=60003760, location_name="Jita")

    def make_contract(self, cid, issued, paid=False, contract_type="item_exchange"):
        contract = CorporateContract.objects.create(
            id=f"10001_{cid}", contract_id=cid, corporation=self.audit,
            acceptor_id=90001, acceptor_name=self.name,
            assignee_id=90001, assignee_name=self.name,
            issuer_id=90001, issuer_name=self.name,
            issuer_corporation_id=10001, issuer_corporation_name=self.name,
            collateral=0, buyout=0, price=100, reward=0, volume=1,
            days_to_complete=14, start_location_id=60003760,
            start_location_name=self.location, end_location_id=60003760,
            end_location_name=self.location, for_corporation=True,
            status="outstanding", contract_type=contract_type,
            availability="corporation", title="Fit", date_issued=issued,
            date_expired=issued + timedelta(days=14),
        )
        CorporateContractSubsidy.objects.create(contract=contract, paid=paid)
        return contract

    @patch("aasubsidy.contracts.reviews.get_fitting_pricing_map", return_value={})
    @patch("aasubsidy.contracts.reviews._bulk_display_issuer_names", return_value={})
    @patch("aasubsidy.contracts.reviews.get_or_match_contracts")
    @patch("aasubsidy.contracts.reviews._effective_corporation_id", side_effect=lambda value: value)
    @patch("aasubsidy.contracts.reviews.get_active_pricing_config", return_value={})
    @patch("aasubsidy.contracts.reviews.SubsidyConfig.active", return_value=SubsidyConfig())
    def test_forced_doctrine_displays_without_review_warning(self, _cfg, _pricing, _corp, matches, _names, _fits):
        contract = self.make_contract(1, self.now)
        result = SimpleNamespace(
            matched_fitting_id=42, matched_fitting_name="Fleet Fit", evidence={},
            match_source="forced", match_status="needs_review", score=50,
            warnings=[{"code": "ambiguous_match"}], hard_failures=[],
        )
        matches.return_value = {int(contract.pk): result}
        rows = reviewer_table(self.now - timedelta(days=30), self.now, 10001)
        self.assertEqual(rows[0]["doctrine"], "<div>Fleet Fit</div>")
        result.match_source = "auto"
        result.warnings = []
        result.score = 80
        rows = reviewer_table(self.now - timedelta(days=30), self.now, 10001)
        self.assertEqual(rows[0]["doctrine"], '<div class="text-warning">Needs review: Fleet Fit</div>')

    @patch("aasubsidy.contracts.reviews._effective_corporation_id", side_effect=lambda value: value)
    @patch("aasubsidy.contracts.reviews.get_active_pricing_config", return_value={})
    @patch("aasubsidy.contracts.reviews.SubsidyConfig.active", return_value=SubsidyConfig())
    def test_unpaid_query_date_boundaries_and_exclusions(self, *_):
        cutoff = self.now - timedelta(days=30)
        old = self.make_contract(1, cutoff - timedelta(seconds=1))
        boundary = self.make_contract(2, cutoff)
        self.make_contract(3, cutoff - timedelta(days=1), paid=True)
        self.make_contract(4, cutoff - timedelta(days=1), contract_type="courier")
        self.make_contract(5, self.now + timedelta(seconds=1))
        recent = reviewable_contracts(cutoff, self.now, 10001)
        all_unpaid = reviewable_contracts(None, self.now, 10001)
        self.assertSetEqual(set(recent.values_list("pk", flat=True)), {boundary.pk})
        self.assertSetEqual(set(all_unpaid.values_list("pk", flat=True)), {old.pk, boundary.pk})

    @patch("aasubsidy.contracts.reviews._effective_corporation_id", side_effect=lambda value: value)
    @patch("aasubsidy.contracts.reviews.get_active_pricing_config", return_value={})
    @patch("aasubsidy.contracts.reviews.SubsidyConfig.active", return_value=SubsidyConfig())
    def test_expanded_query_only_adds_older_pending_reviews(self, *_):
        cutoff = self.now - timedelta(days=30)
        old_pending = self.make_contract(10, cutoff - timedelta(seconds=1))
        old_approved = self.make_contract(11, cutoff - timedelta(days=1))
        old_rejected = self.make_contract(12, cutoff - timedelta(days=1))
        recent_approved = self.make_contract(13, cutoff)
        for contract, status in ((old_approved, 1), (old_rejected, -1), (recent_approved, 1)):
            CorporateContractSubsidy.objects.filter(contract=contract).update(review_status=status)
        expanded = reviewable_contracts(None, self.now, 10001, pending_before=cutoff)
        self.assertSetEqual(set(expanded.values_list("pk", flat=True)), {old_pending.pk, recent_approved.pk})

    @patch("aasubsidy.contracts.reviews.get_fitting_pricing_map", return_value={})
    @patch("aasubsidy.contracts.reviews._bulk_display_issuer_names", return_value={})
    @patch("aasubsidy.contracts.reviews.get_or_match_contracts", return_value={})
    @patch("aasubsidy.contracts.view.timezone.now")
    @patch("aasubsidy.contracts.reviews._effective_corporation_id", side_effect=lambda value: value)
    @patch("aasubsidy.contracts.reviews.get_active_pricing_config", return_value={})
    @patch("aasubsidy.contracts.view.SubsidyConfig.active")
    def test_rollover_warning_requires_old_unpaid_pending_review(self, active, _pricing, _corp, now, matches, _names, _fits):
        now.return_value = self.now
        active.return_value = SubsidyConfig(corporation_id=10001, close_match_threshold=70)
        cutoff = self.now - timedelta(days=30)
        approved = self.make_contract(20, cutoff - timedelta(days=1))
        rejected = self.make_contract(21, cutoff - timedelta(days=1))
        CorporateContractSubsidy.objects.filter(contract=approved).update(review_status=1)
        CorporateContractSubsidy.objects.filter(contract=rejected).update(review_status=-1)
        self.make_contract(22, cutoff - timedelta(days=1), paid=True)
        self.make_contract(23, cutoff)

        request = RequestFactory().get("/")
        request.user = SimpleNamespace(is_authenticated=False)
        view = ReviewerView()
        view.setup(request)
        self.assertFalse(view.get_context_data()["has_older_unpaid"])

        pending = self.make_contract(24, cutoff - timedelta(seconds=1))
        self.assertFalse(view.get_context_data()["has_older_unpaid"])
        matches.return_value = {int(pending.pk): SimpleNamespace(
            matched_fitting_id=None, matched_fitting_name="Fit", evidence={},
            match_source="auto", match_status="matched", score=100,
            warnings=[], hard_failures=[],
        )}
        self.assertTrue(view.get_context_data()["has_older_unpaid"])
        CorporateContractSubsidy.objects.filter(contract=pending).update(review_status=1)
        self.assertFalse(view.get_context_data()["has_older_unpaid"])

    @patch("aasubsidy.contracts.view.Fitting.objects")
    @patch("aasubsidy.contracts.view.reviewer_table", return_value=[])
    @patch("aasubsidy.contracts.view.SubsidyConfig.active")
    @patch("aasubsidy.contracts.view.timezone.now")
    def test_view_switches_between_recent_and_all(self, now, active, table, fits):
        now.return_value = self.now
        active.return_value = SimpleNamespace(corporation_id=10001, close_match_threshold=70)
        for path, expected_start in (("/", self.now - timedelta(days=30)), ("/?all_unresolved=1", None)):
            request = RequestFactory().get(path)
            request.user = SimpleNamespace(is_authenticated=False)
            view = ReviewerView()
            view.setup(request)
            context = view.get_context_data()
            self.assertFalse(context["has_older_unpaid"])
            self.assertEqual(context["show_all_unresolved"], expected_start is None)
            table.assert_called_with(expected_start, self.now, corporation_id=10001, pending_before=self.now - timedelta(days=30) if expected_start is None else None)