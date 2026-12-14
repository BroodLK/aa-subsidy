from datetime import timedelta

from django import template
from django.utils import timezone

from aasubsidy.contracts.reviews import reviewer_table
from aasubsidy.models import SubsidyConfig, UnreadReview

register = template.Library()


def current_review_contract_ids():
    end = timezone.now()
    cfg = SubsidyConfig.active()
    return [
        row["id"] for row in reviewer_table(
            end - timedelta(days=30), end, corporation_id=cfg.corporation_id
        )
    ]


def eligible_unread_reviews(user):
    return UnreadReview.objects.filter(
        user=user, subsidy__contract__contract_id__in=current_review_contract_ids()
    )


@register.simple_tag
def unread_review_count(user):
    if not user.is_authenticated:
        return 0
    return eligible_unread_reviews(user).count()