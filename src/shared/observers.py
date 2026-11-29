
"""Observer pattern for TAMS in-app notifications."""

from abc import ABC, abstractmethod

from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Notification


class Observer(ABC):

    @abstractmethod
    def update(self, subject):
        pass


class Subject:

    def __init__(self):
        self._observers = []

    def attach(self, observer):
        if observer not in self._observers:
            self._observers.append(observer)

    def detach(self, observer):
        if observer in self._observers:
            self._observers.remove(observer)

    def notify(self):
        for observer in tuple(self._observers):
            observer.update(self)


class NotificationSubject(Subject):

    def trigger_event(
        self,
        recipient,
        title,
        message,
        notification_type='account'
    ):

        if recipient is None:
            raise ValidationError(
                'Notification recipient is required.'
            )

        valid_types = dict(Notification.TYPE_CHOICES)

        if notification_type not in valid_types:
            raise ValidationError(
                'Invalid notification type.'
            )

        if not str(title).strip():
            raise ValidationError(
                'Notification title is required.'
            )

        if not str(message).strip():
            raise ValidationError(
                'Notification message is required.'
            )

        self.recipient = recipient
        self.title = str(title)
        self.message = str(message)
        self.notification_type = notification_type

        self.notify()


class InAppNotificationObserver(Observer):

    def update(self, subject):

        Notification.objects.create(
            user=subject.recipient,
            title=subject.title[:255],
            message=subject.message[:255],
            notification_type=subject.notification_type,
            is_read=False,
            created_at=timezone.now()
        )


class PreferenceAwareObserver(InAppNotificationObserver):
    pass
