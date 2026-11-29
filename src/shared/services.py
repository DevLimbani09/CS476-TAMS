
from django.db import transaction

from .observers import (
    NotificationSubject,
    InAppNotificationObserver,
)


def send_notification(
    recipient,
    title,
    message,
    notification_type='account'
):
    """
    Schedule a TAMS in-app notification after
    the current database transaction commits.
    """

    if recipient is None:
        return

    def publish():

        subject = NotificationSubject()

        observer = InAppNotificationObserver()

        subject.attach(observer)

        subject.trigger_event(
            recipient=recipient,
            title=title,
            message=message,
            notification_type=notification_type
        )

    transaction.on_commit(publish)
