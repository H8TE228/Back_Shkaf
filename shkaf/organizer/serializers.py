from rest_framework import serializers

from exchange_points.models import ExchangePoint
from exchange_points.serializers import ExchangePointSerializer
from users.models import User

from .models import (
    InventoryRecord,
    PointApplication,
    PointMember,
    ShiftAssignment,
    VolunteerShift,
)


class PointRoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = PointMember
        fields = ('point', 'role')


class PointMemberSerializer(PointRoleSerializer):
    class Meta(PointRoleSerializer.Meta):
        fields = (*PointRoleSerializer.Meta.fields, 'user')
        read_only_fields = ('point', 'user')


class PointProposalSerializer(ExchangePointSerializer):
    class Meta(ExchangePointSerializer.Meta):
        fields = (
            'address', 'title', 'description', 'opening_hours', 'phone', 'email', 'website',
            'formats', 'item_type_ids',
        )
        read_only_fields = ()

    def as_point_data(self):
        data = dict(self.validated_data)
        address = dict(data['address'])
        coordinates = address.pop('location')
        address.update(latitude=coordinates.y, longitude=coordinates.x)
        data['address'] = address
        data['item_type_ids'] = [item_type.pk for item_type in data.pop('item_types', [])]
        return data


class PointApplicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = PointApplication
        fields = ('id', 'status', 'point', 'point_data', 'created_at', 'reviewed_at')
        read_only_fields = fields


class PointStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExchangePoint
        fields = ('id', 'status')
        extra_kwargs = {'status': {'required': True}}


class InventorySerializer(serializers.ModelSerializer):
    client = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True, deleted_at__isnull=True),
                                                 required=False, allow_null=True)

    class Meta:
        model = InventoryRecord
        fields = ('id', 'item_type', 'direction', 'quantity', 'weight_kg', 'client', 'recorded_by', 'created_at')
        read_only_fields = ('recorded_by', 'created_at')


class ShiftSerializer(serializers.ModelSerializer):
    occupied = serializers.IntegerField(read_only=True)
    my_status = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = VolunteerShift
        fields = ('id', 'starts_at', 'ends_at', 'capacity', 'occupied', 'my_status')

    def validate(self, attrs):
        starts_at = attrs.get('starts_at', getattr(self.instance, 'starts_at', None))
        ends_at = attrs.get('ends_at', getattr(self.instance, 'ends_at', None))
        if starts_at is not None and ends_at is not None and ends_at <= starts_at:
            raise serializers.ValidationError({'ends_at': 'Must be after starts_at.'})
        return attrs


class AssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShiftAssignment
        fields = ('id', 'shift', 'user', 'status')
        read_only_fields = ('shift', 'user', 'status')
