from types import SimpleNamespace
from unittest.mock import patch

from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase

from aasubsidy.contracts.doctrines import (
    DoctrineRequestsAdminView,
    DoctrineRequestsDetailView,
)


class DoctrineAdminTests(SimpleTestCase):
    def test_detail_links_fittings_without_displaying_ids(self):
        source = get_template("admin/doctrine_detail.html").template.source
        self.assertNotIn('"Fitting ID"', source)
        self.assertNotIn("<td>{{ f.id }}</td>", source)
        self.assertIn('href="/fittings/fit/{{ f.id }}/" target="_blank"', source)
        self.assertIn('name="requested_{{ f.id }}"', source)
        self.assertIn('colspan="2"', source)

    def test_list_retains_fit_editor_without_bulk_input(self):
        source = get_template("admin/doctrines.html").template.source
        self.assertNotIn('name="requested"', source)
        self.assertIn("Edit Fittings", source)
        self.assertIn("aasubsidy:doctrine_detail", source)

    def test_bulk_update_is_rejected(self):
        request = RequestFactory().post(
            "/", {"doctrine_name": "Test", "system_id": 1, "requested": 10}
        )
        with patch("aasubsidy.contracts.doctrines.FittingRequest.objects") as requests:
            response = DoctrineRequestsAdminView().post(request)
        self.assertEqual(response.status_code, 400)
        requests.filter.assert_not_called()

    @patch("aasubsidy.contracts.doctrines.messages.success")
    @patch("aasubsidy.contracts.doctrines.FittingRequest.objects")
    @patch("aasubsidy.contracts.doctrines.Fitting.objects")
    def test_individual_fit_update_remains_available(self, fittings, requests, _success):
        fittings.filter.return_value.values_list.return_value = [1, 2]
        first = SimpleNamespace(fitting_id=1, requested=3)
        second = SimpleNamespace(fitting_id=2, requested=4)
        requests.filter.return_value = [first, second]
        request = RequestFactory().post("/", {"system_id": 1, "requested_1": 9})

        response = DoctrineRequestsDetailView().post(request, doctrine_name="Test")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(first.requested, 9)
        self.assertEqual(second.requested, 4)
        requests.bulk_update.assert_called_once_with([first], ["requested"])