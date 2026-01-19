"""Initial migration - create all tables

Revision ID: 001_initial
Revises:
Create Date: 2024-01-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # === EMPLOYEES ===
    op.create_table(
        "employees",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("user_id"),
    )

    # === PROJECTS ===
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_code", sa.String(length=50), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("deadline_date", sa.Date(), nullable=False),
        sa.Column(
            "state",
            sa.Enum("NOT_AGREED", "IN_APPROVAL", "AGREED", "CLOSED", name="projectstate"),
            nullable=False,
            server_default="NOT_AGREED",
        ),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("agreement_link", sa.Text(), nullable=True),
        sa.Column("agreement_message_id", sa.BigInteger(), nullable=True),
        sa.Column("agreement_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("agreed_message_id", sa.BigInteger(), nullable=True),
        sa.Column("agreed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chat_id"),
        sa.UniqueConstraint("project_code"),
    )

    # === MESSAGES ===
    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=False),
        sa.Column("from_user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "from_role",
            sa.Enum("USER", "EMPLOYEE", "OWNER", "UNKNOWN", name="messagerole"),
            nullable=False,
            server_default="UNKNOWN",
        ),
        sa.Column("date_ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "text",
                "voice",
                "video_message",
                "audio",
                "photo",
                "video",
                "document",
                "other",
                name="messagetype",
            ),
            nullable=False,
            server_default="other",
        ),
        sa.Column("reply_to_message_id", sa.BigInteger(), nullable=True),
        sa.Column("has_text", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("text_excerpt", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_messages_project_date", "messages", ["project_id", "date_ts"])
    op.create_index("ix_messages_chat_msg", "messages", ["chat_id", "message_id"])

    # === REQUESTS ===
    op.create_table(
        "requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("OPEN", "CLOSED", name="requeststatus"),
            nullable=False,
            server_default="OPEN",
        ),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_user_message_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "merged_user_messages_count", sa.Integer(), nullable=False, server_default="1"
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_requests_project_status", "requests", ["project_id", "status"])

    # === RESPONSE_EVENTS ===
    op.create_table(
        "response_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("responder_user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "responder_role",
            sa.Enum("EMPLOYEE", "OWNER", name="responderrole"),
            nullable=False,
        ),
        sa.Column("response_message_id", sa.BigInteger(), nullable=False),
        sa.Column("response_time_sec", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["request_id"], ["requests.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_response_events_project_created",
        "response_events",
        ["project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("response_events")
    op.drop_table("requests")
    op.drop_table("messages")
    op.drop_table("projects")
    op.drop_table("employees")

    # Drop enums
    op.execute("DROP TYPE IF EXISTS responderrole")
    op.execute("DROP TYPE IF EXISTS requeststatus")
    op.execute("DROP TYPE IF EXISTS messagetype")
    op.execute("DROP TYPE IF EXISTS messagerole")
    op.execute("DROP TYPE IF EXISTS projectstate")


