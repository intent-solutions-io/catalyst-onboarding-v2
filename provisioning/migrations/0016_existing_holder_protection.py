# catalyst-v2-bbl.25.30. Runs as the migration owner.
#
# A case is marked as an existing mailbox holder by its latest `existing_mailbox_*` event, or by a live holder
# reservation (provisioning.holders.state). For a marked case the database refuses every new request and reservation
# except the two that keep the mailbox, whoever writes: an earlier image, which knows nothing of the mark, would
# otherwise create the person a second mailbox. The function first locks the application row, so two writers cannot
# pass each other.
from django.db import migrations

REQUEST = "provisioning_provisioningrequest"
RESERVATION = "provisioning_addressreservation"
NAME = "catalyst_provisioning_holder_exclusive"

BODY = """
    DECLARE
      latest text;
      holder bigint;
      marked boolean;
    BEGIN
      PERFORM 1 FROM public.applications_application WHERE id = NEW.application_id FOR UPDATE;
      SELECT kind INTO latest FROM public.applications_applicationevent
        WHERE application_id = NEW.application_id
          AND kind IN ('existing_mailbox_recorded', 'existing_mailbox_held', 'existing_mailbox_cleared')
        ORDER BY id DESC LIMIT 1;
      SELECT id INTO holder FROM public.provisioning_addressreservation
        WHERE application_id = NEW.application_id AND basis = 'existing_holder' AND released_at IS NULL;
      marked := COALESCE(latest IN ('existing_mailbox_recorded', 'existing_mailbox_held'), false)
        OR holder IS NOT NULL;
      IF TG_TABLE_NAME = 'provisioning_provisioningrequest' THEN
        IF marked AND (
             latest IS DISTINCT FROM 'existing_mailbox_recorded'
             OR NEW.method <> 'checklist'
             OR NEW.status <> 'active'
             OR NEW.reservation_id IS DISTINCT FROM holder
             OR EXISTS (SELECT 1 FROM public.provisioning_provisioningrequest r
                        WHERE r.application_id = NEW.application_id AND r.status <> 'superseded')) THEN
          RAISE EXCEPTION 'provisioning request refused: the case keeps an existing mailbox'
            USING ERRCODE = 'insufficient_privilege';
        END IF;
      ELSIF NEW.basis = 'existing_holder' THEN
        IF EXISTS (SELECT 1 FROM public.provisioning_provisioningrequest r
                   WHERE r.application_id = NEW.application_id AND r.status <> 'superseded') THEN
          RAISE EXCEPTION 'address reservation refused: the case has a request'
            USING ERRCODE = 'insufficient_privilege';
        END IF;
      ELSIF marked THEN
        RAISE EXCEPTION 'address reservation refused: the case keeps an existing mailbox'
          USING ERRCODE = 'insufficient_privilege';
      END IF;
      RETURN NEW;
    END"""


def protect(apps, schema_editor):
    schema_editor.execute(
        f"CREATE FUNCTION public.{NAME}() RETURNS trigger LANGUAGE plpgsql "
        f"SET search_path = public, pg_temp AS $$ {BODY} $$",
        params=None,
    )
    schema_editor.execute(f"REVOKE ALL ON FUNCTION public.{NAME}() FROM PUBLIC")
    for table in (RESERVATION, REQUEST):
        schema_editor.execute(
            f"CREATE TRIGGER {NAME} BEFORE INSERT ON public.{table} "
            f"FOR EACH ROW EXECUTE FUNCTION public.{NAME}()"
        )


def unprotect(apps, schema_editor):
    for table in (RESERVATION, REQUEST):
        schema_editor.execute(f"DROP TRIGGER IF EXISTS {NAME} ON public.{table}")
    schema_editor.execute(f"DROP FUNCTION IF EXISTS public.{NAME}()")


class Migration(migrations.Migration):
    dependencies = [("provisioning", "0015_existing_holder")]
    operations = [migrations.RunPython(protect, unprotect)]
