# bbl.14.5: a partial index for the health alarm on a one_time_link series that is past its expiry and still holds a sealed
# password (`config.system_health.link_health`). The alarm reads `expires_at` over exactly the rows whose
# `reveal_ciphertext` is set, which are the few links outstanding, so it never scans the table.
#
# Expand-safe (026 section 4): an index adds no column, constraint, grant or trigger. The previous image never names it,
# every write it makes stays valid, and Django ignores an applied migration it does not know, so reverting the image is
# safe. The reverse drops the index and nothing else. (`config.release.contracting()` does not flag an index, so this
# migration has no EXPAND_SAFE entry: the test that pairs the two refuses an entry that no longer needs to be there.)
# A plain CREATE INDEX holds a short write lock on a table of a few thousand rows at most; no column is added, so the
# column-level grants of 0011 are untouched.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("provisioning", "0011_credential_reveal")]

    operations = [
        migrations.AddIndex(
            model_name="credentialsetup",
            index=models.Index(
                condition=models.Q(("reveal_ciphertext__isnull", False)),
                fields=["expires_at"],
                name="setup_sealed_expiry_idx",
            ),
        ),
    ]
