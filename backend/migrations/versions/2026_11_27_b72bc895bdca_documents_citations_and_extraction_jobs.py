"""documents, citations and extraction jobs

Sprint 4 (contract "Backend decisions (Sprint 4)"):
- chat_citations: the checked sources of an assistant reply;
- task_extractions: the result of a `task_extraction` job, with
  proposed_tasks.extraction_id linking its proposals;
- pending_document_deletions: deleted documents whose chunks the AI service
  still has to delete (retried until it answers);
- documents.processing_started_at: when the backend sent it to the AI service.

Revision ID: b72bc895bdca
Revises: 4a858c3e23cc
Create Date: 2026-11-27 17:54:05.574653

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b72bc895bdca'
down_revision: Union[str, Sequence[str], None] = '4a858c3e23cc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('pending_document_deletions',
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('student_id', sa.Uuid(), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('document_id', name=op.f('pk_pending_document_deletions'))
    )
    op.create_table('task_extractions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('student_id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('warnings', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['student_id'], ['students.id'], name=op.f('fk_task_extractions_student_id_students'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_task_extractions'))
    )
    with op.batch_alter_table('task_extractions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_task_extractions_student_id'), ['student_id'], unique=False)

    op.create_table('chat_citations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('message_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('document_name', sa.String(length=255), nullable=False),
    sa.Column('page', sa.Integer(), nullable=True),
    sa.Column('location', sa.String(length=200), nullable=True),
    sa.Column('excerpt', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['message_id'], ['chat_messages.id'], name=op.f('fk_chat_citations_message_id_chat_messages'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_chat_citations'))
    )
    with op.batch_alter_table('chat_citations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_chat_citations_message_id'), ['message_id'], unique=False)

    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('processing_started_at', sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table('proposed_tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('extraction_id', sa.Uuid(), nullable=True))
        batch_op.create_index(batch_op.f('ix_proposed_tasks_extraction_id'), ['extraction_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_proposed_tasks_extraction_id_task_extractions'), 'task_extractions', ['extraction_id'], ['id'], ondelete='SET NULL')



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('proposed_tasks', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_proposed_tasks_extraction_id_task_extractions'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_proposed_tasks_extraction_id'))
        batch_op.drop_column('extraction_id')

    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.drop_column('processing_started_at')

    with op.batch_alter_table('chat_citations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_chat_citations_message_id'))

    op.drop_table('chat_citations')
    with op.batch_alter_table('task_extractions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_task_extractions_student_id'))

    op.drop_table('task_extractions')
    op.drop_table('pending_document_deletions')
