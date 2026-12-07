from django.db.models import F, OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions

from shkaf.pagination import StandardPagination

from .models import Item, ItemView
from .querysets import PUBLIC_STATUSES, existing_items, visible_items
from .serializers import (
    ItemSerializer,
    RecentlyViewedItemSerializer,
    RecommendedItemsParamsSerializer,
)


@method_decorator(never_cache, name='dispatch')
@extend_schema(tags=['items'], parameters=[RecommendedItemsParamsSerializer])
class RecommendedItemsView(generics.ListAPIView):
    """Активные похожие вещи или подборка по типам недавно просмотренных вещей."""

    queryset = Item.objects.none()
    serializer_class = ItemSerializer
    pagination_class = StandardPagination
    permission_classes = (permissions.AllowAny,)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return self.queryset

        params = RecommendedItemsParamsSerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        item_id = params.validated_data.get('item_id')
        user = self.request.user
        items = existing_items().filter(status=Item.Status.ACTIVE)
        if user.is_authenticated:
            items = items.exclude(owner=user)

        if item_id is not None:
            item_type_id = get_object_or_404(visible_items(user).values_list('item_type_id', flat=True), pk=item_id)
            return items.filter(item_type_id=item_type_id).exclude(pk=item_id)

        if not user.is_authenticated:
            return items

        last_view_of_type = (
            ItemView.objects.filter(
                user=user,
                item__item_type_id=OuterRef('item_type_id'),
                item__status__in=PUBLIC_STATUSES,
                item__deleted_at__isnull=True,
                item__owner__deleted_at__isnull=True,
            )
            .order_by('-viewed_at')
            .values('viewed_at')[:1]
        )
        return items.alias(last_view=Subquery(last_view_of_type)).order_by(
            F('last_view').desc(nulls_last=True), '-created_at', '-pk',
        )


@method_decorator(never_cache, name='dispatch')
@extend_schema(tags=['me'])
class RecentlyViewedItemsView(generics.ListAPIView):
    """История просмотров текущего пользователя, начиная с последнего."""

    queryset = Item.objects.none()
    serializer_class = RecentlyViewedItemSerializer
    pagination_class = StandardPagination
    permission_classes = (permissions.IsAuthenticated,)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return self.queryset
        return (
            existing_items()
            .filter(views__user=self.request.user, status__in=PUBLIC_STATUSES)
            .annotate(viewed_at=F('views__viewed_at'))
            .order_by('-viewed_at', '-pk')
        )
