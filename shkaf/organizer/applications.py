from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from exchange_points.models import ExchangePoint
from users.models import User

from .models import PointApplication, PointMember
from .serializers import PointProposalSerializer


@transaction.atomic
def review_point_application(application_id, reviewer, *, approve):
    application = PointApplication.objects.select_for_update().get(pk=application_id)
    if application.status != PointApplication.Status.PENDING:
        raise ValidationError('Заявка уже рассмотрена.')

    now = timezone.now()
    if approve:
        active_organizers = User.objects.select_for_update().filter(role=User.Role.ORGANIZER, is_active=True)
        if not active_organizers.filter(pk=application.applicant_id).exists():
            raise ValidationError('Автор заявки должен быть действующим организатором.')
        proposal = PointProposalSerializer(data=application.point_data)
        proposal.is_valid(raise_exception=True)
        point = proposal.save(status=ExchangePoint.Status.ACTIVE, verified_at=now, verified_by=reviewer)
        PointMember.objects.create(point=point, user_id=application.applicant_id, role=PointMember.Role.ORGANIZER)
        application.point = point
        application.status = PointApplication.Status.APPROVED
    else:
        application.status = PointApplication.Status.REJECTED

    application.reviewed_by = reviewer
    application.reviewed_at = now
    application.save(update_fields=('point', 'status', 'reviewed_by', 'reviewed_at'))
    return application
