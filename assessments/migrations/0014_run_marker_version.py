"""t1x.3: record the injection-marker set each assessment run was assessed under.

Expand-only for image rollback: the column has a database default of 1 (every existing run was assessed under marker
set 1), so a previous image that never names it still inserts valid rows. The one-success-per-snapshot constraint
gains the marker set, so a snapshot flagged only by a superseded set can succeed once more under the current one; a
previous image never creates such a second run. No grant, trigger or immutable-record guard changes: the column is
written at insert only, which the table-level INSERT grant already covers, and the run-result trigger is unchanged.
"""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("assessments", "0013_clarification_approval_purposes")]

    operations = [
        migrations.AddField(
            model_name="assessmentrun",
            name="marker_version",
            field=models.PositiveSmallIntegerField(db_default=1),
        ),
        migrations.RemoveConstraint(
            model_name="assessmentrun", name="assessment_run_one_success_per_snapshot"
        ),
        migrations.AddConstraint(
            model_name="assessmentrun",
            constraint=models.UniqueConstraint(
                condition=Q(status="succeeded"),
                fields=("application", "snapshot_sha256", "marker_version"),
                name="assessment_run_one_success_per_snapshot",
            ),
        ),
    ]
