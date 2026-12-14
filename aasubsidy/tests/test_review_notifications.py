from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from aasubsidy.contracts.view import ApproveView, UserStatsView
from aasubsidy.models import CorporateContractSubsidy, SubsidyConfig, UnreadReview
from aasubsidy.templatetags.subsidy_notifications import unread_review_count
from aasubsidy.tests import test_review_page


class ReviewNotificationTests(TestCase):
    setUp = test_review_page.ReviewPageTests.setUp
    make_contract = test_review_page.ReviewPageTests.make_contract

    @patch("aasubsidy.contracts.reviews.get_fitting_pricing_map", return_value={})
    @patch("aasubsidy.contracts.reviews._bulk_display_issuer_names", return_value={})
    @patch("aasubsidy.contracts.reviews.get_or_match_contracts", return_value={})
    @patch("aasubsidy.contracts.reviews.get_active_pricing_config", return_value={})
    @patch("aasubsidy.contracts.reviews._effective_corporation_id", side_effect=lambda value: value)
    @patch("aasubsidy.contracts.view._effective_corporation_id", side_effect=lambda value: value)
    @patch("aasubsidy.contracts.view.SubsidyConfig.active")
    def test_creation_count_and_clearing_follow_current_board(self, active, *_):
        active.return_value = SubsidyConfig(corporation_id=10001, close_match_threshold=70)
        user = get_user_model().objects.create_user(username="pilot")
        recent = self.make_contract(200, self.now - timedelta(days=1))
        old = self.make_contract(201, self.now - timedelta(days=31))
        paid = self.make_contract(202, self.now - timedelta(days=1), paid=True)
        excluded = self.make_contract(203, self.now - timedelta(days=1), contract_type="courier")
        for contract in (recent, old, paid, excluded):
            CorporateContractSubsidy.objects.filter(contract=contract).update(review_status=1)
            UnreadReview.objects.create(user=user, subsidy=contract.aasubsidy_meta)
        self.assertEqual(unread_review_count(user), 1)

        for path, expected in (("/?view=all", 1), ("/", 0)):
            request = RequestFactory().get(path)
            request.user = user
            view = UserStatsView()
            view.setup(request)
            with patch("aasubsidy.contracts.view._all_character_ids_for_user", return_value=[90001]):
                view.get_context_data()
            self.assertEqual(unread_review_count(user), expected)
        self.assertEqual(UnreadReview.objects.filter(user=user).count(), 3)

        with patch("aasubsidy.contracts.view.CharacterOwnership.objects") as ownership, patch("aasubsidy.contracts.view.messages.success"):
            ownership.filter.return_value.values_list.return_value.first.return_value = user.pk
            for contract in (old, paid, excluded):
                CorporateContractSubsidy.objects.filter(contract=contract).update(review_status=0)
                UnreadReview.objects.filter(user=user, subsidy=contract.aasubsidy_meta).delete()
                self.assertEqual(ApproveView().post(RequestFactory().post("/"), contract.contract_id).status_code, 200)
            self.assertFalse(UnreadReview.objects.filter(user=user).exists())