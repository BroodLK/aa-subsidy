from datetime import timedelta

from allianceauth.eveonline.models import EveCorporationInfo
from corptools.models import (
    CorporateContract,
    CorporationAudit,
    EveName,
)
from django.test import TestCase
from django.utils import timezone

from aasubsidy.contracts.filters import (
    apply_contract_exclusions,
    normalize_title_patterns,
    should_ignore_contract,
    title_matches_patterns,
    wildcard_pattern_to_regex,
)
from aasubsidy.models import SubsidyConfig

LocationModel = CorporateContract._meta.get_field("start_location_name").related_model
SolarSystemModel = LocationModel._meta.get_field("system").related_model


class TestContractFilters(TestCase):
    def test_normalize_title_patterns(self):
        self.assertEqual(
            normalize_title_patterns("INDY-*\n \nHAUL-*"),
            ["INDY-*", "HAUL-*"],
        )

    def test_wildcard_pattern_to_regex(self):
        self.assertEqual(wildcard_pattern_to_regex("INDY-*"), r"^INDY\-.*$")

    def test_title_matches_patterns(self):
        self.assertTrue(title_matches_patterns("INDY-BULK-01", ["INDY-*"]))
        self.assertFalse(title_matches_patterns("PVP-BULK-01", ["INDY-*"]))

    def test_should_ignore_zero_isk_contract(self):
        self.assertTrue(
            should_ignore_contract(
                title="Combat Contract",
                price=0,
                title_patterns=[],
                ignore_zero_isk_contracts=True,
            )
        )

    def test_should_ignore_title_pattern(self):
        self.assertTrue(
            should_ignore_contract(
                title="INDY-Freighter",
                price=1000,
                title_patterns="INDY-*",
                ignore_zero_isk_contracts=False,
            )
        )
        self.assertFalse(
            should_ignore_contract(
                title="Nova - [Sleip] DPS",
                price=1000,
                title_patterns="INDY-*",
                ignore_zero_isk_contracts=True,
            )
        )

    def test_apply_contract_exclusions(self):
        corp = EveCorporationInfo.objects.create(
            corporation_id=10001,
            corporation_name="Test Corp",
            corporation_ticker="TEST",
            member_count=10,
        )
        audit = CorporationAudit.objects.create(corporation=corp)
        now = timezone.now()
        name = EveName.objects.create(
            eve_id=90001, name="Test Pilot", category="character"
        )
        loc = LocationModel.objects.create(
            location_id=60003760, location_name="Jita IV-4"
        )

        def _make_c(cid, **kwargs):
            defaults = {
                "id": f"10001_{cid}",
                "contract_id": cid,
                "corporation": audit,
                "acceptor_id": 90001,
                "acceptor_name": name,
                "assignee_id": 90001,
                "assignee_name": name,
                "issuer_id": 90001,
                "issuer_name": name,
                "issuer_corporation_id": 10001,
                "issuer_corporation_name": name,
                "collateral": 0,
                "buyout": 0,
                "price": 100000000,
                "reward": 0,
                "volume": 5000,
                "days_to_complete": 14,
                "start_location_id": 60003760,
                "start_location_name": loc,
                "end_location_id": 60003760,
                "end_location_name": loc,
                "for_corporation": True,
                "status": "outstanding",
                "contract_type": "item_exchange",
                "availability": "corporation",
                "title": "Doctrine Fit",
                "date_issued": now,
                "date_expired": now + timedelta(days=14),
            }
            defaults.update(kwargs)
            return CorporateContract.objects.create(**defaults)

        c_item = _make_c(1, contract_type="item_exchange", title="Doctrine Fit")
        c_courier = _make_c(2, contract_type="courier", title="Freight Haul")
        c_deleted = _make_c(
            3,
            contract_type="item_exchange",
            status="deleted",
            title="Cancelled Contract",
        )
        c_zero = _make_c(4, contract_type="item_exchange", price=0, title="Zero ISK")
        c_indy = _make_c(5, contract_type="item_exchange", title="INDY-Freighter")

        cfg = SubsidyConfig(
            deleted_check=True,
            ignore_zero_isk_contracts=True,
            ignored_contract_title_patterns="INDY-*",
        )
        qs = CorporateContract.objects.all()
        filtered_qs = apply_contract_exclusions(qs, cfg)

        self.assertEqual(list(filtered_qs.values_list("id", flat=True)), ["10001_1"])
