from django.contrib.auth.password_validation import validate_password
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from organizer.serializers import PointRoleSerializer
from users.models import User

ASSIGNABLE_ACCOUNT_ROLES = (User.Role.USER, User.Role.ORGANIZER)


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['email'] = user.email
        return token


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            'id',
            'email',
            'username',
            'first_name',
            'last_name',
            'phone_number',
            'city',
            'district',
            'avatar',
            'role',
            'points_balance',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'role', 'points_balance', 'created_at', 'updated_at',)


class MeSerializer(UserSerializer):
    point_roles = PointRoleSerializer(source='point_memberships', many=True, read_only=True)
    can_manage_roles = serializers.BooleanField(read_only=True)

    class Meta(UserSerializer.Meta):
        fields = (*UserSerializer.Meta.fields, 'point_roles', 'can_manage_roles')


class UserRoleSerializer(serializers.ModelSerializer):
    role = serializers.ChoiceField(choices=ASSIGNABLE_ACCOUNT_ROLES)

    class Meta:
        model = User
        fields = ('id', 'role')
        read_only_fields = ('id',)

    def validate_role(self, role):
        if self.instance.is_staff or self.instance.is_superuser or self.instance.role not in ASSIGNABLE_ACCOUNT_ROLES:
            raise serializers.ValidationError(
                'The role of a staff member, moderator or administrator cannot be changed here.'
            )
        return role

    def update(self, instance, validated_data):
        role = validated_data['role']
        if instance.role != role:
            instance.role = role
            instance.save(update_fields=('role', 'updated_at'))
        return instance


class PublicUserRatingSerializer(serializers.Serializer):
    average = serializers.FloatField(allow_null=True)
    count = serializers.IntegerField()


class PublicUserSerializer(serializers.ModelSerializer):
    rating = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ('id', 'username', 'first_name', 'avatar', 'city', 'created_at', 'rating')
        read_only_fields = fields

    @extend_schema_field(PublicUserRatingSerializer)
    def get_rating(self, user):
        return {
            'average': None if user.rating_average is None else round(user.rating_average, 1),
            'count': user.rating_count,
        }


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True, required=True, validators=[validate_password]
    )
    password2 = serializers.CharField(write_only=True, required=True)

    class Meta:
        model = User
        fields = (
            'id',
            'email',
            'username',
            'phone_number',
            'password',
            'password2',
            'created_at',
        )
        read_only_fields = ('id', 'created_at',)
        extra_kwargs = {'phone_number': {'write_only': True}}

    def validate(self, attrs):
        if attrs['password'] != attrs['password2']:
            raise serializers.ValidationError({
                "password": "Password fields don't match."
            })
        return attrs

    def create(self, validated_data):
        validated_data.pop('password2')
        return User.objects.create_user(**validated_data)


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(required=True)
    new_password = serializers.CharField(
        required=True, validators=[validate_password]
    )

    def validate_old_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError("Old password is not correct")
        return value

    def update(self, instance, validated_data):
        instance.set_password(validated_data['new_password'])
        instance.save()
        return instance
