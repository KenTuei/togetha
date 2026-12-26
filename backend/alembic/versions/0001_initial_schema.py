"""Create the initial Togetha database schema."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.create_table('users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('display_name', sa.String(length=120), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_users_email_lower', 'users', [sa.literal_column('lower(email)')], unique=True)
    op.create_table('events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('description', sa.String(), nullable=True),
    sa.Column('status', sa.Enum('draft', 'published', 'cancelled', name='event_status'), nullable=False),
    sa.Column('visibility', sa.Enum('private', 'link_only', name='event_visibility'), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('all_day', sa.Boolean(), nullable=False),
    sa.Column('capacity', sa.Integer(), nullable=True),
    sa.Column('location_name', sa.String(length=200), nullable=True),
    sa.Column('location_address', sa.String(length=500), nullable=True),
    sa.Column('latitude', sa.Numeric(precision=9, scale=6), nullable=True),
    sa.Column('longitude', sa.Numeric(precision=9, scale=6), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('(latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL)', name='ck_events_coordinates_pair'),
    sa.CheckConstraint('capacity IS NULL OR capacity > 0', name='ck_events_positive_capacity'),
    sa.CheckConstraint('ends_at > starts_at', name='ck_events_ends_after_starts'),
    sa.CheckConstraint('latitude IS NULL OR latitude BETWEEN -90 AND 90', name='ck_events_latitude_range'),
    sa.CheckConstraint('longitude IS NULL OR longitude BETWEEN -180 AND 180', name='ck_events_longitude_range'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_events_owner_starts_at', 'events', ['owner_id', 'starts_at'], unique=False)
    op.create_index('ix_events_status_starts_at', 'events', ['status', 'starts_at'], unique=False)
    op.create_table('event_collaborators',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('added_by_user_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['added_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_event_collaborators_event_user', 'event_collaborators', ['event_id', 'user_id'], unique=True)
    op.create_table('event_reminders',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('created_by_user_id', sa.Uuid(), nullable=False),
    sa.Column('remind_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_event_reminders_event_time', 'event_reminders', ['event_id', 'remind_at'], unique=True)
    op.create_table('event_share_links',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('created_by_user_id', sa.Uuid(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('disabled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('length(token_hash) = 64', name='ck_event_share_links_token_hash_length'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('ix_event_share_links_event_disabled', 'event_share_links', ['event_id', 'disabled_at'], unique=False)
    op.create_table('invitations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('inviter_id', sa.Uuid(), nullable=False),
    sa.Column('invitee_user_id', sa.Uuid(), nullable=True),
    sa.Column('invitee_name', sa.String(length=120), nullable=True),
    sa.Column('invitee_email', sa.String(length=320), nullable=True),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('length(token_hash) = 64', name='ck_invitations_token_hash_length'),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['invitee_user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['inviter_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'event_id', name='uq_invitations_id_event'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('ix_invitations_event_revoked_expires', 'invitations', ['event_id', 'revoked_at', 'expires_at'], unique=False)
    op.create_index('uq_invitations_event_invitee_user', 'invitations', ['event_id', 'invitee_user_id'], unique=True, postgresql_where=sa.text('invitee_user_id IS NOT NULL AND revoked_at IS NULL'))
    op.create_table('notifications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('event_id', sa.Uuid(), nullable=True),
    sa.Column('recipient_email', sa.String(length=320), nullable=True),
    sa.Column('channel', sa.Enum('in_app', 'email', name='notification_channel'), nullable=False),
    sa.Column('notification_type', sa.Enum('invitation', 'rsvp_update', 'event_update', 'event_cancelled', 'reminder', name='notification_type'), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('body', sa.String(), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('user_id IS NOT NULL OR recipient_email IS NOT NULL', name='ck_notifications_has_recipient'),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_notifications_user_read_created', 'notifications', ['user_id', 'read_at', 'created_at'], unique=False)
    op.create_table('user_event_reminders',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('remind_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_user_event_reminders_due', 'user_event_reminders', ['sent_at', 'remind_at'], unique=False)
    op.create_index('uq_user_event_reminders_event_user_time', 'user_event_reminders', ['event_id', 'user_id', 'remind_at'], unique=True)
    op.create_table('rsvps',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('invitation_id', sa.Uuid(), nullable=True),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('guest_name', sa.String(length=120), nullable=True),
    sa.Column('guest_email', sa.String(length=320), nullable=True),
    sa.Column('access_token_hash', sa.String(length=64), nullable=True),
    sa.Column('status', sa.Enum('going', 'maybe', 'cant_make_it', name='rsvp_status'), nullable=False),
    sa.Column('responded_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('(user_id IS NOT NULL AND access_token_hash IS NULL) OR (user_id IS NULL AND access_token_hash IS NOT NULL)', name='ck_rsvps_identity'),
    sa.CheckConstraint('access_token_hash IS NULL OR length(access_token_hash) = 64', name='ck_rsvps_access_token_hash_length'),
    sa.CheckConstraint('user_id IS NOT NULL OR guest_name IS NOT NULL', name='ck_rsvps_guest_name'),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['invitation_id', 'event_id'], ['invitations.id', 'invitations.event_id'], name='fk_rsvps_invitation_event', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('access_token_hash')
    )
    op.create_index('ix_rsvps_event_status', 'rsvps', ['event_id', 'status'], unique=False)
    op.create_index('uq_rsvps_event_invitation', 'rsvps', ['event_id', 'invitation_id'], unique=True)
    op.create_index('uq_rsvps_event_user', 'rsvps', ['event_id', 'user_id'], unique=True)
    # ### end Alembic commands ###


def downgrade() -> None:
    op.drop_index('uq_rsvps_event_user', table_name='rsvps')
    op.drop_index('uq_rsvps_event_invitation', table_name='rsvps')
    op.drop_index('ix_rsvps_event_status', table_name='rsvps')
    op.drop_table('rsvps')
    op.drop_index('uq_user_event_reminders_event_user_time', table_name='user_event_reminders')
    op.drop_index('ix_user_event_reminders_due', table_name='user_event_reminders')
    op.drop_table('user_event_reminders')
    op.drop_index('ix_notifications_user_read_created', table_name='notifications')
    op.drop_table('notifications')
    op.drop_index('uq_invitations_event_invitee_user', table_name='invitations', postgresql_where=sa.text('invitee_user_id IS NOT NULL AND revoked_at IS NULL'))
    op.drop_index('ix_invitations_event_revoked_expires', table_name='invitations')
    op.drop_table('invitations')
    op.drop_index('ix_event_share_links_event_disabled', table_name='event_share_links')
    op.drop_table('event_share_links')
    op.drop_index('uq_event_reminders_event_time', table_name='event_reminders')
    op.drop_table('event_reminders')
    op.drop_index('uq_event_collaborators_event_user', table_name='event_collaborators')
    op.drop_table('event_collaborators')
    op.drop_index('ix_events_status_starts_at', table_name='events')
    op.drop_index('ix_events_owner_starts_at', table_name='events')
    op.drop_table('events')
    op.drop_index('uq_users_email_lower', table_name='users')
    op.drop_table('users')
    # ### end Alembic commands ###
    op.execute("DROP TYPE rsvp_status")
    op.execute("DROP TYPE notification_type")
    op.execute("DROP TYPE notification_channel")
    op.execute("DROP TYPE event_visibility")
    op.execute("DROP TYPE event_status")
