"""Initial schema."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


run_status = sa.Enum("queued", "running", "completed", "failed", name="runstatus")
case_status = sa.Enum("completed", "failed", name="casestatus")


def upgrade() -> None:
    bind = op.get_bind()
    run_status.create(bind, checkfirst=True)
    case_status.create(bind, checkfirst=True)

    op.create_table(
        "runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("suite_name", sa.String(length=80), nullable=False),
        sa.Column("suite_version", sa.String(length=32), nullable=False),
        sa.Column("executor_name", sa.String(length=80), nullable=False),
        sa.Column("executor_version", sa.String(length=32), nullable=False),
        sa.Column("primary_metric", sa.String(length=64), nullable=False),
        sa.Column("status", run_status, nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("config_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("dataset_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("replay_of_run_id", sa.String(length=36), nullable=True),
        sa.Column("root_run_id", sa.String(length=36), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_hits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["replay_of_run_id"], ["runs.id"], name=op.f("fk_runs_replay_of_run_id_runs")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
    )
    op.create_index(
        op.f("ix_runs_config_fingerprint"), "runs", ["config_fingerprint"], unique=False
    )
    op.create_index(op.f("ix_runs_replay_of_run_id"), "runs", ["replay_of_run_id"], unique=False)
    op.create_index(op.f("ix_runs_root_run_id"), "runs", ["root_run_id"], unique=False)
    op.create_index(op.f("ix_runs_status"), "runs", ["status"], unique=False)
    op.create_index(op.f("ix_runs_suite_name"), "runs", ["suite_name"], unique=False)

    op.create_table(
        "execution_cache",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("suite_name", sa.String(length=80), nullable=False),
        sa.Column("suite_version", sa.String(length=32), nullable=False),
        sa.Column("executor_name", sa.String(length=80), nullable=False),
        sa.Column("executor_version", sa.String(length=32), nullable=False),
        sa.Column("case_id", sa.String(length=120), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("output_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_execution_cache")),
    )
    op.create_index(
        op.f("ix_execution_cache_case_id"), "execution_cache", ["case_id"], unique=False
    )
    op.create_index(
        op.f("ix_execution_cache_executor_name"), "execution_cache", ["executor_name"], unique=False
    )
    op.create_index(
        op.f("ix_execution_cache_input_fingerprint"),
        "execution_cache",
        ["input_fingerprint"],
        unique=False,
    )
    op.create_index(
        op.f("ix_execution_cache_suite_name"), "execution_cache", ["suite_name"], unique=False
    )

    op.create_table(
        "run_cases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=120), nullable=False),
        sa.Column("slices", sa.JSON(), nullable=False),
        sa.Column("status", case_status, nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("cached", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("output_json", sa.JSON(), nullable=True),
        sa.Column("metrics_json", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("artifact_path", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_run_cases_run_id_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run_cases")),
        sa.UniqueConstraint("run_id", "case_id", name=op.f("uq_run_cases_run_id")),
    )
    op.create_index(op.f("ix_run_cases_case_id"), "run_cases", ["case_id"], unique=False)
    op.create_index(
        op.f("ix_run_cases_input_fingerprint"), "run_cases", ["input_fingerprint"], unique=False
    )
    op.create_index(op.f("ix_run_cases_run_id"), "run_cases", ["run_id"], unique=False)

    op.create_table(
        "artifacts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("case_row_id", sa.String(length=36), nullable=True),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column(
            "content_type", sa.String(length=80), nullable=False, server_default="application/json"
        ),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_row_id"], ["run_cases.id"], name=op.f("fk_artifacts_case_row_id_run_cases")
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_artifacts_run_id_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_artifacts")),
    )
    op.create_index(op.f("ix_artifacts_run_id"), "artifacts", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_artifacts_run_id"), table_name="artifacts")
    op.drop_table("artifacts")

    op.drop_index(op.f("ix_run_cases_run_id"), table_name="run_cases")
    op.drop_index(op.f("ix_run_cases_input_fingerprint"), table_name="run_cases")
    op.drop_index(op.f("ix_run_cases_case_id"), table_name="run_cases")
    op.drop_table("run_cases")

    op.drop_index(op.f("ix_execution_cache_suite_name"), table_name="execution_cache")
    op.drop_index(op.f("ix_execution_cache_input_fingerprint"), table_name="execution_cache")
    op.drop_index(op.f("ix_execution_cache_executor_name"), table_name="execution_cache")
    op.drop_index(op.f("ix_execution_cache_case_id"), table_name="execution_cache")
    op.drop_table("execution_cache")

    op.drop_index(op.f("ix_runs_suite_name"), table_name="runs")
    op.drop_index(op.f("ix_runs_status"), table_name="runs")
    op.drop_index(op.f("ix_runs_root_run_id"), table_name="runs")
    op.drop_index(op.f("ix_runs_replay_of_run_id"), table_name="runs")
    op.drop_index(op.f("ix_runs_config_fingerprint"), table_name="runs")
    op.drop_table("runs")

    bind = op.get_bind()
    case_status.drop(bind, checkfirst=True)
    run_status.drop(bind, checkfirst=True)
