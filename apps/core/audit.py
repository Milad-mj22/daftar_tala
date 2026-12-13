from .models import Audit


def audit(user, obj, action, description=""):
    return Audit.objects.create(
        created_by=user, action=action, object_type=obj._meta.label_lower,
        object_id=obj.pk, description=description,
    )

