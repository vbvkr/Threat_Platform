"""Phase 3 security operations: rules, detections, alerts, hosts, cases, validation, retention and reports.

Existing tables keep all their rows. Two things change in them: inference_runs accepts the source "reanalysis",
and anomaly_results loses investigation_id, which no version of the application ever filled.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


SOURCES = ("single", "batch", "dataset", "capture", "replay", "live")


def _set_sources(sources: tuple) -> None:
    op.drop_constraint(op.f("ck_inference_runs_source_valid"), "inference_runs", type_="check")
    op.create_check_constraint(op.f("ck_inference_runs_source_valid"), "inference_runs", f"source IN {sources!r}")


def upgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT count(investigation_id) FROM anomaly_results")):
        raise RuntimeError("anomaly_results.investigation_id holds data; move it before running this migration.")
    _set_sources((*SOURCES, "reanalysis"))
    op.create_table('cases',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('description', sa.String(), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('owner', sa.String(length=120), nullable=True),
    sa.Column('resolution', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind = 'incident' OR status <> 'contained'", name=op.f('ck_cases_contained_is_for_incidents')),
    sa.CheckConstraint("kind IN ('investigation', 'incident')", name=op.f('ck_cases_kind_valid')),
    sa.CheckConstraint("severity IN ('info', 'low', 'medium', 'high', 'critical')", name=op.f('ck_cases_severity_valid')),
    sa.CheckConstraint("status IN ('open', 'in_progress', 'contained', 'resolved', 'closed')", name=op.f('ck_cases_status_valid')),
    sa.CheckConstraint("status NOT IN ('resolved', 'closed') OR resolution IS NOT NULL", name=op.f('ck_cases_resolution_given')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cases')),
    sa.UniqueConstraint('number', name=op.f('uq_cases_number'))
    )
    op.create_index(op.f('ix_cases_created_at'), 'cases', ['created_at'], unique=False)
    op.create_index(op.f('ix_cases_kind'), 'cases', ['kind'], unique=False)
    op.create_index(op.f('ix_cases_severity'), 'cases', ['severity'], unique=False)
    op.create_index(op.f('ix_cases_status'), 'cases', ['status'], unique=False)
    op.create_table('detection_rules',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('current_version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("kind IN ('flow', 'window')", name=op.f('ck_detection_rules_kind_valid')),
    sa.CheckConstraint("status IN ('draft', 'enabled', 'disabled', 'archived')", name=op.f('ck_detection_rules_status_valid')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_detection_rules')),
    sa.UniqueConstraint('name', name=op.f('uq_detection_rules_name'))
    )
    op.create_index(op.f('ix_detection_rules_created_at'), 'detection_rules', ['created_at'], unique=False)
    op.create_index(op.f('ix_detection_rules_kind'), 'detection_rules', ['kind'], unique=False)
    op.create_index(op.f('ix_detection_rules_status'), 'detection_rules', ['status'], unique=False)
    op.create_table('retention_policies',
    sa.Column('category', sa.String(length=32), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('keep_days', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=16), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("action IN ('delete', 'archive')", name=op.f('ck_retention_policies_action_valid')),
    sa.CheckConstraint('keep_days >= 1', name=op.f('ck_retention_policies_keep_days_positive')),
    sa.PrimaryKeyConstraint('category', name=op.f('pk_retention_policies'))
    )
    op.create_table('saved_searches',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.String(), nullable=False),
    sa.Column('query', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_saved_searches')),
    sa.UniqueConstraint('name', name=op.f('uq_saved_searches_name'))
    )
    op.create_index(op.f('ix_saved_searches_created_at'), 'saved_searches', ['created_at'], unique=False)
    op.create_table('case_evidence',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('case_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('description', sa.String(), nullable=False),
    sa.Column('file_id', sa.Uuid(), nullable=True),
    sa.Column('reference_id', sa.Uuid(), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("(kind = 'file') = (file_id IS NOT NULL)", name=op.f('ck_case_evidence_file_has_file')),
    sa.CheckConstraint("kind IN ('file', 'capture', 'dataset', 'validation', 'reanalysis', 'report', 'explanation')", name=op.f('ck_case_evidence_kind_valid')),
    sa.ForeignKeyConstraint(['case_id'], ['cases.id'], name=op.f('fk_case_evidence_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['file_id'], ['stored_files.id'], name=op.f('fk_case_evidence_file_id_stored_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_evidence')),
    sa.UniqueConstraint('file_id', name=op.f('uq_case_evidence_file_id'))
    )
    op.create_index(op.f('ix_case_evidence_case_id'), 'case_evidence', ['case_id'], unique=False)
    op.create_index(op.f('ix_case_evidence_reference_id'), 'case_evidence', ['reference_id'], unique=False)
    op.create_table('case_findings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('case_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('description', sa.String(), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('verdict', sa.String(length=24), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("severity IN ('info', 'low', 'medium', 'high', 'critical')", name=op.f('ck_case_findings_severity_valid')),
    sa.CheckConstraint("verdict IN ('confirmed_malicious', 'suspicious', 'benign', 'inconclusive')", name=op.f('ck_case_findings_verdict_valid')),
    sa.ForeignKeyConstraint(['case_id'], ['cases.id'], name=op.f('fk_case_findings_case_id_cases'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_findings'))
    )
    op.create_index(op.f('ix_case_findings_case_id'), 'case_findings', ['case_id'], unique=False)
    op.create_table('case_notes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('case_id', sa.Uuid(), nullable=False),
    sa.Column('text', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['case_id'], ['cases.id'], name=op.f('fk_case_notes_case_id_cases'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_notes'))
    )
    op.create_index(op.f('ix_case_notes_case_id'), 'case_notes', ['case_id'], unique=False)
    op.create_table('detection_rule_versions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('rule_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('description', sa.String(), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('definition', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('change_note', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("severity IN ('info', 'low', 'medium', 'high', 'critical')", name=op.f('ck_detection_rule_versions_severity_valid')),
    sa.ForeignKeyConstraint(['rule_id'], ['detection_rules.id'], name=op.f('fk_detection_rule_versions_rule_id_detection_rules'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_detection_rule_versions')),
    sa.UniqueConstraint('rule_id', 'version', name=op.f('uq_detection_rule_versions_rule_id_version'))
    )
    op.create_table('reports',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('format', sa.String(length=8), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('parameters', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('details', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('file_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("format IN ('pdf', 'csv')", name=op.f('ck_reports_format_valid')),
    sa.ForeignKeyConstraint(['file_id'], ['stored_files.id'], name=op.f('fk_reports_file_id_stored_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_reports')),
    sa.UniqueConstraint('file_id', name=op.f('uq_reports_file_id'))
    )
    op.create_index(op.f('ix_reports_created_at'), 'reports', ['created_at'], unique=False)
    op.create_index(op.f('ix_reports_kind'), 'reports', ['kind'], unique=False)
    op.create_table('retention_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('policies', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('result', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('archive_file_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['archive_file_id'], ['stored_files.id'], name=op.f('fk_retention_runs_archive_file_id_stored_files'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_retention_runs'))
    )
    op.create_index(op.f('ix_retention_runs_archive_file_id'), 'retention_runs', ['archive_file_id'], unique=False)
    op.create_index(op.f('ix_retention_runs_created_at'), 'retention_runs', ['created_at'], unique=False)
    op.create_table('search_executions',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('saved_search_id', sa.Uuid(), nullable=True),
    sa.Column('query', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('total', sa.BigInteger(), nullable=False),
    sa.Column('milliseconds', sa.Float(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['saved_search_id'], ['saved_searches.id'], name=op.f('fk_search_executions_saved_search_id_saved_searches'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_search_executions'))
    )
    op.create_index(op.f('ix_search_executions_created_at'), 'search_executions', ['created_at'], unique=False)
    op.create_index(op.f('ix_search_executions_saved_search_id'), 'search_executions', ['saved_search_id'], unique=False)
    op.create_table('alert_groups',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('correlation_key', sa.String(length=64), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('detection_type', sa.String(length=120), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('capture_id', sa.Uuid(), nullable=True),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('src_ip', postgresql.INET(), nullable=True),
    sa.Column('dst_ip', postgresql.INET(), nullable=True),
    sa.Column('first_occurrence', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_occurrence', sa.DateTime(timezone=True), nullable=False),
    sa.Column('alert_count', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("severity IN ('info', 'low', 'medium', 'high', 'critical')", name=op.f('ck_alert_groups_severity_valid')),
    sa.ForeignKeyConstraint(['capture_id'], ['captures.id'], name=op.f('fk_alert_groups_capture_id_captures'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['session_id'], ['monitoring_sessions.id'], name=op.f('fk_alert_groups_session_id_monitoring_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alert_groups'))
    )
    op.create_index(op.f('ix_alert_groups_capture_id'), 'alert_groups', ['capture_id'], unique=False)
    op.create_index(op.f('ix_alert_groups_dst_ip'), 'alert_groups', ['dst_ip'], unique=False)
    op.create_index('ix_alert_groups_key', 'alert_groups', ['correlation_key', 'last_occurrence'], unique=False)
    op.create_index(op.f('ix_alert_groups_last_occurrence'), 'alert_groups', ['last_occurrence'], unique=False)
    op.create_index(op.f('ix_alert_groups_session_id'), 'alert_groups', ['session_id'], unique=False)
    op.create_index(op.f('ix_alert_groups_src_ip'), 'alert_groups', ['src_ip'], unique=False)
    op.create_table('hosts',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('ip', postgresql.INET(), nullable=False),
    sa.Column('capture_id', sa.Uuid(), nullable=True),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('first_seen', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen', sa.DateTime(timezone=True), nullable=False),
    sa.Column('flows_as_source', sa.BigInteger(), nullable=False),
    sa.Column('flows_as_destination', sa.BigInteger(), nullable=False),
    sa.Column('wire_bytes', sa.BigInteger(), nullable=False),
    sa.Column('protocols', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.CheckConstraint('(capture_id IS NULL) <> (session_id IS NULL)', name=op.f('ck_hosts_one_context')),
    sa.ForeignKeyConstraint(['capture_id'], ['captures.id'], name=op.f('fk_hosts_capture_id_captures'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['session_id'], ['monitoring_sessions.id'], name=op.f('fk_hosts_session_id_monitoring_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_hosts')),
    sa.UniqueConstraint('capture_id', 'ip', name=op.f('uq_hosts_capture_id_ip')),
    sa.UniqueConstraint('session_id', 'ip', name=op.f('uq_hosts_session_id_ip'))
    )
    op.create_index(op.f('ix_hosts_ip'), 'hosts', ['ip'], unique=False)
    op.create_index(op.f('ix_hosts_last_seen'), 'hosts', ['last_seen'], unique=False)
    op.create_table('host_observations',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('host_id', sa.BigInteger(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('value', sa.String(length=255), nullable=False),
    sa.Column('source', sa.String(length=24), nullable=False),
    sa.Column('first_seen', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen', sa.DateTime(timezone=True), nullable=False),
    sa.Column('count', sa.BigInteger(), nullable=False),
    sa.CheckConstraint("kind IN ('mac', 'hostname')", name=op.f('ck_host_observations_kind_valid')),
    sa.ForeignKeyConstraint(['host_id'], ['hosts.id'], name=op.f('fk_host_observations_host_id_hosts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_host_observations')),
    sa.UniqueConstraint('host_id', 'kind', 'value', 'source', name=op.f('uq_host_observations_host_id_kind_value_source'))
    )
    op.create_index(op.f('ix_host_observations_value'), 'host_observations', ['value'], unique=False)
    op.create_table('validation_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('error_message', sa.String(), nullable=True),
    sa.Column('job_id', sa.Uuid(), nullable=True),
    sa.Column('model_version_id', sa.Uuid(), nullable=True),
    sa.Column('split_id', sa.Uuid(), nullable=True),
    sa.Column('capture_id', sa.Uuid(), nullable=True),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('configuration', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('results', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('limitations', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind IN ('dataset', 'replay', 'rules')", name=op.f('ck_validation_runs_kind_valid')),
    sa.CheckConstraint("status IN ('pending', 'running', 'completed', 'failed', 'cancelled')", name=op.f('ck_validation_runs_status_valid')),
    sa.ForeignKeyConstraint(['capture_id'], ['captures.id'], name=op.f('fk_validation_runs_capture_id_captures'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_validation_runs_job_id_jobs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['model_version_id'], ['model_versions.id'], name=op.f('fk_validation_runs_model_version_id_model_versions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['session_id'], ['monitoring_sessions.id'], name=op.f('fk_validation_runs_session_id_monitoring_sessions'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['split_id'], ['dataset_splits.id'], name=op.f('fk_validation_runs_split_id_dataset_splits'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_validation_runs'))
    )
    op.create_index(op.f('ix_validation_runs_capture_id'), 'validation_runs', ['capture_id'], unique=False)
    op.create_index(op.f('ix_validation_runs_created_at'), 'validation_runs', ['created_at'], unique=False)
    op.create_index(op.f('ix_validation_runs_job_id'), 'validation_runs', ['job_id'], unique=False)
    op.create_index(op.f('ix_validation_runs_kind'), 'validation_runs', ['kind'], unique=False)
    op.create_index(op.f('ix_validation_runs_model_version_id'), 'validation_runs', ['model_version_id'], unique=False)
    op.create_index(op.f('ix_validation_runs_session_id'), 'validation_runs', ['session_id'], unique=False)
    op.create_index(op.f('ix_validation_runs_split_id'), 'validation_runs', ['split_id'], unique=False)
    op.create_table('detection_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('origin', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('creates_alerts', sa.Boolean(), nullable=False),
    sa.Column('capture_id', sa.Uuid(), nullable=True),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('inference_run_id', sa.Uuid(), nullable=True),
    sa.Column('configuration', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('summary', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('error_message', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("origin IN ('capture', 'replay', 'live', 'rule_test')", name=op.f('ck_detection_runs_origin_valid')),
    sa.CheckConstraint("status IN ('pending', 'running', 'completed', 'failed', 'cancelled')", name=op.f('ck_detection_runs_status_valid')),
    sa.ForeignKeyConstraint(['capture_id'], ['captures.id'], name=op.f('fk_detection_runs_capture_id_captures'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['inference_run_id'], ['inference_runs.id'], name=op.f('fk_detection_runs_inference_run_id_inference_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['session_id'], ['monitoring_sessions.id'], name=op.f('fk_detection_runs_session_id_monitoring_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_detection_runs'))
    )
    op.create_index(op.f('ix_detection_runs_capture_id'), 'detection_runs', ['capture_id'], unique=False)
    op.create_index(op.f('ix_detection_runs_created_at'), 'detection_runs', ['created_at'], unique=False)
    op.create_index(op.f('ix_detection_runs_inference_run_id'), 'detection_runs', ['inference_run_id'], unique=False)
    op.create_index(op.f('ix_detection_runs_origin'), 'detection_runs', ['origin'], unique=False)
    op.create_index(op.f('ix_detection_runs_session_id'), 'detection_runs', ['session_id'], unique=False)
    op.create_table('historical_analyses',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('error_message', sa.String(), nullable=True),
    sa.Column('job_id', sa.Uuid(), nullable=True),
    sa.Column('capture_id', sa.Uuid(), nullable=True),
    sa.Column('dataset_version_id', sa.Uuid(), nullable=True),
    sa.Column('source_sha256', sa.String(length=64), nullable=False),
    sa.Column('baseline_run_id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=True),
    sa.Column('model_version_id', sa.Uuid(), nullable=False),
    sa.Column('feature_schema_id', sa.Uuid(), nullable=False),
    sa.Column('preprocessing', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('comparison', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('changes_file_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('pending', 'running', 'completed', 'failed', 'cancelled')", name=op.f('ck_historical_analyses_status_valid')),
    sa.CheckConstraint('(capture_id IS NULL) <> (dataset_version_id IS NULL)', name=op.f('ck_historical_analyses_one_source')),
    sa.ForeignKeyConstraint(['baseline_run_id'], ['inference_runs.id'], name=op.f('fk_historical_analyses_baseline_run_id_inference_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['capture_id'], ['captures.id'], name=op.f('fk_historical_analyses_capture_id_captures'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['changes_file_id'], ['stored_files.id'], name=op.f('fk_historical_analyses_changes_file_id_stored_files'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['dataset_version_id'], ['dataset_versions.id'], name=op.f('fk_historical_analyses_dataset_version_id_dataset_versions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['feature_schema_id'], ['feature_schemas.id'], name=op.f('fk_historical_analyses_feature_schema_id_feature_schemas'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_historical_analyses_job_id_jobs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['model_version_id'], ['model_versions.id'], name=op.f('fk_historical_analyses_model_version_id_model_versions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['run_id'], ['inference_runs.id'], name=op.f('fk_historical_analyses_run_id_inference_runs'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_historical_analyses'))
    )
    op.create_index(op.f('ix_historical_analyses_baseline_run_id'), 'historical_analyses', ['baseline_run_id'], unique=False)
    op.create_index(op.f('ix_historical_analyses_capture_id'), 'historical_analyses', ['capture_id'], unique=False)
    op.create_index(op.f('ix_historical_analyses_changes_file_id'), 'historical_analyses', ['changes_file_id'], unique=False)
    op.create_index(op.f('ix_historical_analyses_created_at'), 'historical_analyses', ['created_at'], unique=False)
    op.create_index(op.f('ix_historical_analyses_dataset_version_id'), 'historical_analyses', ['dataset_version_id'], unique=False)
    op.create_index(op.f('ix_historical_analyses_feature_schema_id'), 'historical_analyses', ['feature_schema_id'], unique=False)
    op.create_index(op.f('ix_historical_analyses_job_id'), 'historical_analyses', ['job_id'], unique=False)
    op.create_index(op.f('ix_historical_analyses_model_version_id'), 'historical_analyses', ['model_version_id'], unique=False)
    op.create_index(op.f('ix_historical_analyses_run_id'), 'historical_analyses', ['run_id'], unique=False)
    op.create_table('validation_results',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('candidate', sa.String(length=160), nullable=False),
    sa.Column('outcome', sa.String(length=16), nullable=False),
    sa.Column('correct_class', sa.Boolean(), nullable=True),
    sa.Column('truth', sa.String(length=100), nullable=True),
    sa.Column('predicted', sa.String(length=160), nullable=True),
    sa.Column('confidence', sa.Float(), nullable=True),
    sa.Column('source_row', sa.BigInteger(), nullable=True),
    sa.Column('flow_id', sa.BigInteger(), nullable=True),
    sa.Column('details', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.CheckConstraint("outcome IN ('true_positive', 'false_positive', 'true_negative', 'false_negative', 'unlabelled')", name=op.f('ck_validation_results_outcome_valid')),
    sa.ForeignKeyConstraint(['flow_id'], ['network_flows.id'], name=op.f('fk_validation_results_flow_id_network_flows'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['run_id'], ['validation_runs.id'], name=op.f('fk_validation_results_run_id_validation_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_validation_results'))
    )
    op.create_index(op.f('ix_validation_results_flow_id'), 'validation_results', ['flow_id'], unique=False)
    op.create_index('ix_validation_results_run', 'validation_results', ['run_id', 'candidate', 'outcome'], unique=False)
    op.create_table('rule_executions',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('rule_version_id', sa.Uuid(), nullable=True),
    sa.Column('flows_evaluated', sa.BigInteger(), nullable=False),
    sa.Column('matches', sa.BigInteger(), nullable=False),
    sa.Column('undetermined', sa.BigInteger(), nullable=False),
    sa.Column('seconds', sa.Float(), nullable=False),
    sa.Column('result', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['rule_version_id'], ['detection_rule_versions.id'], name=op.f('fk_rule_executions_rule_version_id_detection_rule_versions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['detection_runs.id'], name=op.f('fk_rule_executions_run_id_detection_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rule_executions'))
    )
    op.create_index(op.f('ix_rule_executions_rule_version_id'), 'rule_executions', ['rule_version_id'], unique=False)
    op.create_index(op.f('ix_rule_executions_run_id'), 'rule_executions', ['run_id'], unique=False)
    op.create_table('detection_events',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('detection_type', sa.String(length=120), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('severity_basis', sa.String(), nullable=False),
    sa.Column('confidence', sa.Float(), nullable=True),
    sa.Column('score', sa.Float(), nullable=True),
    sa.Column('threshold', sa.Float(), nullable=True),
    sa.Column('model_version_id', sa.Uuid(), nullable=True),
    sa.Column('rule_version_id', sa.Uuid(), nullable=True),
    sa.Column('builtin', sa.String(length=64), nullable=True),
    sa.Column('origin', sa.String(length=16), nullable=False),
    sa.Column('capture_id', sa.Uuid(), nullable=True),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('flow_id', sa.BigInteger(), nullable=True),
    sa.Column('prediction_id', sa.BigInteger(), nullable=True),
    sa.Column('anomaly_id', sa.BigInteger(), nullable=True),
    sa.Column('src_ip', postgresql.INET(), nullable=True),
    sa.Column('dst_ip', postgresql.INET(), nullable=True),
    sa.Column('dst_port', sa.Integer(), nullable=True),
    sa.Column('protocol', sa.String(length=16), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('evidence', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("(source <> 'model' OR model_version_id IS NOT NULL) AND (source <> 'anomaly' OR model_version_id IS NOT NULL) AND (source NOT IN ('flow_rule', 'window_rule') OR rule_version_id IS NOT NULL) AND (source NOT IN ('statistic', 'behaviour') OR builtin IS NOT NULL)", name=op.f('ck_detection_events_names_its_detector')),
    sa.CheckConstraint("origin IN ('capture', 'replay', 'live')", name=op.f('ck_detection_events_origin_valid')),
    sa.CheckConstraint("severity IN ('info', 'low', 'medium', 'high', 'critical')", name=op.f('ck_detection_events_severity_valid')),
    sa.CheckConstraint("source IN ('model', 'anomaly', 'flow_rule', 'window_rule', 'statistic', 'behaviour')", name=op.f('ck_detection_events_source_valid')),
    sa.CheckConstraint('confidence BETWEEN 0 AND 1', name=op.f('ck_detection_events_confidence_range')),
    sa.ForeignKeyConstraint(['anomaly_id'], ['anomaly_results.id'], name=op.f('fk_detection_events_anomaly_id_anomaly_results'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['capture_id'], ['captures.id'], name=op.f('fk_detection_events_capture_id_captures'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['flow_id'], ['network_flows.id'], name=op.f('fk_detection_events_flow_id_network_flows'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['model_version_id'], ['model_versions.id'], name=op.f('fk_detection_events_model_version_id_model_versions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['prediction_id'], ['predictions.id'], name=op.f('fk_detection_events_prediction_id_predictions'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['rule_version_id'], ['detection_rule_versions.id'], name=op.f('fk_detection_events_rule_version_id_detection_rule_versions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['run_id'], ['detection_runs.id'], name=op.f('fk_detection_events_run_id_detection_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['session_id'], ['monitoring_sessions.id'], name=op.f('fk_detection_events_session_id_monitoring_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_detection_events')),
    sa.UniqueConstraint('fingerprint', name=op.f('uq_detection_events_fingerprint'))
    )
    op.create_index(op.f('ix_detection_events_anomaly_id'), 'detection_events', ['anomaly_id'], unique=False)
    op.create_index(op.f('ix_detection_events_capture_id'), 'detection_events', ['capture_id'], unique=False)
    op.create_index('ix_detection_events_context', 'detection_events', ['capture_id', 'session_id', 'occurred_at'], unique=False)
    op.create_index(op.f('ix_detection_events_created_at'), 'detection_events', ['created_at'], unique=False)
    op.create_index(op.f('ix_detection_events_dst_ip'), 'detection_events', ['dst_ip'], unique=False)
    op.create_index(op.f('ix_detection_events_flow_id'), 'detection_events', ['flow_id'], unique=False)
    op.create_index(op.f('ix_detection_events_model_version_id'), 'detection_events', ['model_version_id'], unique=False)
    op.create_index('ix_detection_events_occurred', 'detection_events', ['occurred_at', 'id'], unique=False)
    op.create_index(op.f('ix_detection_events_origin'), 'detection_events', ['origin'], unique=False)
    op.create_index(op.f('ix_detection_events_prediction_id'), 'detection_events', ['prediction_id'], unique=False)
    op.create_index(op.f('ix_detection_events_rule_version_id'), 'detection_events', ['rule_version_id'], unique=False)
    op.create_index(op.f('ix_detection_events_run_id'), 'detection_events', ['run_id'], unique=False)
    op.create_index(op.f('ix_detection_events_session_id'), 'detection_events', ['session_id'], unique=False)
    op.create_index(op.f('ix_detection_events_severity'), 'detection_events', ['severity'], unique=False)
    op.create_index(op.f('ix_detection_events_src_ip'), 'detection_events', ['src_ip'], unique=False)
    op.create_index('ix_detection_events_type', 'detection_events', ['source', 'detection_type'], unique=False)
    op.create_table('alerts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('detection_id', sa.BigInteger(), nullable=False),
    sa.Column('group_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('description', sa.String(), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('resolution_note', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("severity IN ('info', 'low', 'medium', 'high', 'critical')", name=op.f('ck_alerts_severity_valid')),
    sa.CheckConstraint("status IN ('new', 'acknowledged', 'investigating', 'resolved', 'false_positive')", name=op.f('ck_alerts_status_valid')),
    sa.ForeignKeyConstraint(['detection_id'], ['detection_events.id'], name=op.f('fk_alerts_detection_id_detection_events'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['group_id'], ['alert_groups.id'], name=op.f('fk_alerts_group_id_alert_groups'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alerts')),
    sa.UniqueConstraint('detection_id', name=op.f('uq_alerts_detection_id'))
    )
    op.create_index(op.f('ix_alerts_created_at'), 'alerts', ['created_at'], unique=False)
    op.create_index(op.f('ix_alerts_group_id'), 'alerts', ['group_id'], unique=False)
    op.create_index(op.f('ix_alerts_occurred_at'), 'alerts', ['occurred_at'], unique=False)
    op.create_index(op.f('ix_alerts_severity'), 'alerts', ['severity'], unique=False)
    op.create_index('ix_alerts_status_occurred', 'alerts', ['status', 'occurred_at'], unique=False)
    op.create_table('detection_flows',
    sa.Column('detection_id', sa.BigInteger(), nullable=False),
    sa.Column('flow_id', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['detection_id'], ['detection_events.id'], name=op.f('fk_detection_flows_detection_id_detection_events'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['flow_id'], ['network_flows.id'], name=op.f('fk_detection_flows_flow_id_network_flows'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('detection_id', 'flow_id', name=op.f('pk_detection_flows'))
    )
    op.create_index(op.f('ix_detection_flows_flow_id'), 'detection_flows', ['flow_id'], unique=False)
    op.create_table('activity_events',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('category', sa.String(length=24), nullable=False),
    sa.Column('action', sa.String(length=40), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=True),
    sa.Column('details', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('alert_id', sa.Uuid(), nullable=True),
    sa.Column('case_id', sa.Uuid(), nullable=True),
    sa.Column('rule_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['alert_id'], ['alerts.id'], name=op.f('fk_activity_events_alert_id_alerts'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['case_id'], ['cases.id'], name=op.f('fk_activity_events_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['rule_id'], ['detection_rules.id'], name=op.f('fk_activity_events_rule_id_detection_rules'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_activity_events'))
    )
    op.create_index(op.f('ix_activity_events_alert_id'), 'activity_events', ['alert_id'], unique=False)
    op.create_index(op.f('ix_activity_events_case_id'), 'activity_events', ['case_id'], unique=False)
    op.create_index(op.f('ix_activity_events_category'), 'activity_events', ['category'], unique=False)
    op.create_index(op.f('ix_activity_events_created_at'), 'activity_events', ['created_at'], unique=False)
    op.create_index(op.f('ix_activity_events_rule_id'), 'activity_events', ['rule_id'], unique=False)
    op.create_table('case_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('case_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('alert_id', sa.Uuid(), nullable=True),
    sa.Column('flow_id', sa.BigInteger(), nullable=True),
    sa.Column('host_id', sa.BigInteger(), nullable=True),
    sa.Column('investigation_id', sa.Uuid(), nullable=True),
    sa.Column('snapshot', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("kind IN ('alert', 'flow', 'host', 'investigation')", name=op.f('ck_case_links_kind_valid')),
    sa.CheckConstraint('num_nonnulls(alert_id, flow_id, host_id, investigation_id) <= 1', name=op.f('ck_case_links_one_target')),
    sa.ForeignKeyConstraint(['alert_id'], ['alerts.id'], name=op.f('fk_case_links_alert_id_alerts'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['case_id'], ['cases.id'], name=op.f('fk_case_links_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['flow_id'], ['network_flows.id'], name=op.f('fk_case_links_flow_id_network_flows'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['host_id'], ['hosts.id'], name=op.f('fk_case_links_host_id_hosts'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['investigation_id'], ['cases.id'], name=op.f('fk_case_links_investigation_id_cases'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_links')),
    sa.UniqueConstraint('case_id', 'alert_id', name=op.f('uq_case_links_case_id_alert_id')),
    sa.UniqueConstraint('case_id', 'flow_id', name=op.f('uq_case_links_case_id_flow_id')),
    sa.UniqueConstraint('case_id', 'host_id', name=op.f('uq_case_links_case_id_host_id')),
    sa.UniqueConstraint('case_id', 'investigation_id', name=op.f('uq_case_links_case_id_investigation_id'))
    )
    op.create_index(op.f('ix_case_links_alert_id'), 'case_links', ['alert_id'], unique=False)
    op.create_index(op.f('ix_case_links_flow_id'), 'case_links', ['flow_id'], unique=False)
    op.create_index(op.f('ix_case_links_host_id'), 'case_links', ['host_id'], unique=False)
    op.create_index(op.f('ix_case_links_investigation_id'), 'case_links', ['investigation_id'], unique=False)
    op.drop_index(op.f('ix_anomaly_results_investigation_id'), table_name='anomaly_results')
    op.drop_constraint(op.f('fk_anomaly_results_investigation_id_investigations'), 'anomaly_results', type_='foreignkey')
    op.drop_column('anomaly_results', 'investigation_id')


def downgrade() -> None:
    op.execute("DELETE FROM inference_runs WHERE source = 'reanalysis'")  # The older version cannot represent them.
    _set_sources(SOURCES)
    op.add_column('anomaly_results', sa.Column('investigation_id', sa.INTEGER(), autoincrement=False, nullable=True))
    op.create_foreign_key(op.f('fk_anomaly_results_investigation_id_investigations'), 'anomaly_results', 'investigations', ['investigation_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_anomaly_results_investigation_id'), 'anomaly_results', ['investigation_id'], unique=False)
    op.drop_index(op.f('ix_case_links_investigation_id'), table_name='case_links')
    op.drop_index(op.f('ix_case_links_host_id'), table_name='case_links')
    op.drop_index(op.f('ix_case_links_flow_id'), table_name='case_links')
    op.drop_index(op.f('ix_case_links_alert_id'), table_name='case_links')
    op.drop_table('case_links')
    op.drop_index(op.f('ix_activity_events_rule_id'), table_name='activity_events')
    op.drop_index(op.f('ix_activity_events_created_at'), table_name='activity_events')
    op.drop_index(op.f('ix_activity_events_category'), table_name='activity_events')
    op.drop_index(op.f('ix_activity_events_case_id'), table_name='activity_events')
    op.drop_index(op.f('ix_activity_events_alert_id'), table_name='activity_events')
    op.drop_table('activity_events')
    op.drop_index(op.f('ix_detection_flows_flow_id'), table_name='detection_flows')
    op.drop_table('detection_flows')
    op.drop_index('ix_alerts_status_occurred', table_name='alerts')
    op.drop_index(op.f('ix_alerts_severity'), table_name='alerts')
    op.drop_index(op.f('ix_alerts_occurred_at'), table_name='alerts')
    op.drop_index(op.f('ix_alerts_group_id'), table_name='alerts')
    op.drop_index(op.f('ix_alerts_created_at'), table_name='alerts')
    op.drop_table('alerts')
    op.drop_index('ix_detection_events_type', table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_src_ip'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_severity'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_session_id'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_run_id'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_rule_version_id'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_prediction_id'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_origin'), table_name='detection_events')
    op.drop_index('ix_detection_events_occurred', table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_model_version_id'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_flow_id'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_dst_ip'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_created_at'), table_name='detection_events')
    op.drop_index('ix_detection_events_context', table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_capture_id'), table_name='detection_events')
    op.drop_index(op.f('ix_detection_events_anomaly_id'), table_name='detection_events')
    op.drop_table('detection_events')
    op.drop_index(op.f('ix_rule_executions_run_id'), table_name='rule_executions')
    op.drop_index(op.f('ix_rule_executions_rule_version_id'), table_name='rule_executions')
    op.drop_table('rule_executions')
    op.drop_index('ix_validation_results_run', table_name='validation_results')
    op.drop_index(op.f('ix_validation_results_flow_id'), table_name='validation_results')
    op.drop_table('validation_results')
    op.drop_index(op.f('ix_historical_analyses_run_id'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_model_version_id'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_job_id'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_feature_schema_id'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_dataset_version_id'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_created_at'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_changes_file_id'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_capture_id'), table_name='historical_analyses')
    op.drop_index(op.f('ix_historical_analyses_baseline_run_id'), table_name='historical_analyses')
    op.drop_table('historical_analyses')
    op.drop_index(op.f('ix_detection_runs_session_id'), table_name='detection_runs')
    op.drop_index(op.f('ix_detection_runs_origin'), table_name='detection_runs')
    op.drop_index(op.f('ix_detection_runs_inference_run_id'), table_name='detection_runs')
    op.drop_index(op.f('ix_detection_runs_created_at'), table_name='detection_runs')
    op.drop_index(op.f('ix_detection_runs_capture_id'), table_name='detection_runs')
    op.drop_table('detection_runs')
    op.drop_index(op.f('ix_validation_runs_split_id'), table_name='validation_runs')
    op.drop_index(op.f('ix_validation_runs_session_id'), table_name='validation_runs')
    op.drop_index(op.f('ix_validation_runs_model_version_id'), table_name='validation_runs')
    op.drop_index(op.f('ix_validation_runs_kind'), table_name='validation_runs')
    op.drop_index(op.f('ix_validation_runs_job_id'), table_name='validation_runs')
    op.drop_index(op.f('ix_validation_runs_created_at'), table_name='validation_runs')
    op.drop_index(op.f('ix_validation_runs_capture_id'), table_name='validation_runs')
    op.drop_table('validation_runs')
    op.drop_index(op.f('ix_host_observations_value'), table_name='host_observations')
    op.drop_table('host_observations')
    op.drop_index(op.f('ix_hosts_last_seen'), table_name='hosts')
    op.drop_index(op.f('ix_hosts_ip'), table_name='hosts')
    op.drop_table('hosts')
    op.drop_index(op.f('ix_alert_groups_src_ip'), table_name='alert_groups')
    op.drop_index(op.f('ix_alert_groups_session_id'), table_name='alert_groups')
    op.drop_index(op.f('ix_alert_groups_last_occurrence'), table_name='alert_groups')
    op.drop_index('ix_alert_groups_key', table_name='alert_groups')
    op.drop_index(op.f('ix_alert_groups_dst_ip'), table_name='alert_groups')
    op.drop_index(op.f('ix_alert_groups_capture_id'), table_name='alert_groups')
    op.drop_table('alert_groups')
    op.drop_index(op.f('ix_search_executions_saved_search_id'), table_name='search_executions')
    op.drop_index(op.f('ix_search_executions_created_at'), table_name='search_executions')
    op.drop_table('search_executions')
    op.drop_index(op.f('ix_retention_runs_created_at'), table_name='retention_runs')
    op.drop_index(op.f('ix_retention_runs_archive_file_id'), table_name='retention_runs')
    op.drop_table('retention_runs')
    op.drop_index(op.f('ix_reports_kind'), table_name='reports')
    op.drop_index(op.f('ix_reports_created_at'), table_name='reports')
    op.drop_table('reports')
    op.drop_table('detection_rule_versions')
    op.drop_index(op.f('ix_case_notes_case_id'), table_name='case_notes')
    op.drop_table('case_notes')
    op.drop_index(op.f('ix_case_findings_case_id'), table_name='case_findings')
    op.drop_table('case_findings')
    op.drop_index(op.f('ix_case_evidence_reference_id'), table_name='case_evidence')
    op.drop_index(op.f('ix_case_evidence_case_id'), table_name='case_evidence')
    op.drop_table('case_evidence')
    op.drop_index(op.f('ix_saved_searches_created_at'), table_name='saved_searches')
    op.drop_table('saved_searches')
    op.drop_table('retention_policies')
    op.drop_index(op.f('ix_detection_rules_status'), table_name='detection_rules')
    op.drop_index(op.f('ix_detection_rules_kind'), table_name='detection_rules')
    op.drop_index(op.f('ix_detection_rules_created_at'), table_name='detection_rules')
    op.drop_table('detection_rules')
    op.drop_index(op.f('ix_cases_status'), table_name='cases')
    op.drop_index(op.f('ix_cases_severity'), table_name='cases')
    op.drop_index(op.f('ix_cases_kind'), table_name='cases')
    op.drop_index(op.f('ix_cases_created_at'), table_name='cases')
    op.drop_table('cases')
