from types import SimpleNamespace

from app.models.rewards import CampaignType
from app.services.campaign_notifications import (
    create_campaign_activation_notification,
)


async def test_personal_gift_activation_does_not_queue_broadcast():
    class FakeDB:
        def __init__(self):
            self.added = []

        def add(self, item):
            self.added.append(item)

    db = FakeDB()
    campaign = SimpleNamespace(campaign_type=CampaignType.PERSONAL_GIFT)

    await create_campaign_activation_notification(db, campaign)

    assert db.added == []
