# catalyst-v2-bbl.25.30. Runs as the migration owner.
#
# A case is marked as an existing mailbox holder by its latest `existing_mailbox_*` event, or by a live holder
# reservation (provisioning.holders.state). For a marked case the database refuses every new request and reservation
# except those that keep the mailbox (and, once the case has ended, the stopped request on which a person decides
# about it), whoever writes: an earlier image, which knows nothing of the mark, would
# otherwise create the person a second mailbox. The function first locks the application row, so two writers cannot
# pass each other.
#
# It also refuses the move of an existing request of a marked case to `approved` or `create_pending`, which needs no
# insert: an earlier image would approve a request made before the mark and then create the mailbox. A request already
# in a creating status may still settle back (`create_pending` or `create_uncertain` to `approved`, after a read found
# no mailbox) and do nothing else: a move to `create_pending` is refused from every other status.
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
      IF TG_OP = 'UPDATE' THEN
        IF NEW.status NOT IN ('approved', 'create_pending') OR NEW.status = OLD.status
           OR (NEW.status = 'approved' AND OLD.status IN ('create_pending', 'create_uncertain')) THEN
          RETURN NEW;
        END IF;
      END IF;
      PERFORM 1 FROM public.applications_application WHERE id = NEW.application_id FOR UPDATE;
      SELECT kind INTO latest FROM public.applications_applicationevent
        WHERE application_id = NEW.application_id
          AND kind IN ('existing_mailbox_recorded', 'existing_mailbox_held', 'existing_mailbox_cleared')
        ORDER BY id DESC LIMIT 1;
      SELECT id INTO holder FROM public.provisioning_addressreservation
        WHERE application_id = NEW.application_id AND basis = 'existing_holder' AND released_at IS NULL;
      marked := COALESCE(latest IN ('existing_mailbox_recorded', 'existing_mailbox_held'), false)
        OR holder IS NOT NULL;
      IF TG_OP = 'UPDATE' THEN
        IF marked AND NEW.reservation_id IS DISTINCT FROM holder THEN
          RAISE EXCEPTION 'provisioning request refused: the case keeps an existing mailbox'
            USING ERRCODE = 'insufficient_privilege';
        END IF;
      ELSIF TG_TABLE_NAME = 'provisioning_provisioningrequest' THEN
        IF marked AND (
             NEW.method <> 'checklist'
             OR NEW.reservation_id IS DISTINCT FROM holder
             OR EXISTS (SELECT 1 FROM public.provisioning_provisioningrequest r
                        WHERE r.application_id = NEW.application_id AND r.status <> 'superseded')
             OR NOT (
               (latest IS NOT DISTINCT FROM 'existing_mailbox_recorded' AND NEW.status = 'active')
               OR (NEW.status = 'stopped' AND NEW.stop_requested_at IS NOT NULL AND NEW.approved_by = ''
                   AND EXISTS (SELECT 1 FROM public.applications_application a
                               WHERE a.id = NEW.application_id AND a.stage IN ('withdrawn', 'closed'))))) THEN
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
    schema_editor.execute(
        f"CREATE TRIGGER {NAME}_status BEFORE UPDATE OF status ON public.{REQUEST} "
        f"FOR EACH ROW EXECUTE FUNCTION public.{NAME}()"
    )


def unprotect(apps, schema_editor):
    schema_editor.execute(f"DROP TRIGGER IF EXISTS {NAME}_status ON public.{REQUEST}")
    for table in (RESERVATION, REQUEST):
        schema_editor.execute(f"DROP TRIGGER IF EXISTS {NAME} ON public.{table}")
    schema_editor.execute(f"DROP FUNCTION IF EXISTS public.{NAME}()")


class Migration(migrations.Migration):
    dependencies = [("provisioning", "0015_existing_holder")]
    operations = [migrations.RunPython(protect, unprotect)]
