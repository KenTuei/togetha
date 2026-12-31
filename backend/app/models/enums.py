from enum import Enum

from sqlalchemy import Enum as SQLAlchemyEnum


class EventVisibility(str, Enum):
    PRIVATE = "private"
    LINK_ONLY = "link_only"


class UserRole(str, Enum):
    USER = "user"
    ADMIN = "admin"


class EventStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CANCELLED = "cancelled"


class RSVPStatus(str, Enum):
    GOING = "going"
    MAYBE = "maybe"
    CANT_MAKE_IT = "cant_make_it"


class NotificationChannel(str, Enum):
    IN_APP = "in_app"
    EMAIL = "email"


class NotificationType(str, Enum):
    INVITATION = "invitation"
    RSVP_UPDATE = "rsvp_update"
    EVENT_UPDATE = "event_update"
    EVENT_CANCELLED = "event_cancelled"
    REMINDER = "reminder"


def enum_type(enum_class: type[Enum], name: str) -> SQLAlchemyEnum:
    return SQLAlchemyEnum(
        enum_class,
        name=name,
        values_callable=lambda members: [member.value for member in members],
    )
