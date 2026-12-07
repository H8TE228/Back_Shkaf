from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views
from .discovery import RecentlyViewedItemsView, RecommendedItemsView

router = SimpleRouter(trailing_slash=False)
router.register('items', views.ItemViewSet, basename='item')
router.register('itemTypes', views.ItemTypeViewSet, basename='item-type')

urlpatterns = [
    path('items/recommended', RecommendedItemsView.as_view(), name='recommended-items'),
    path('me/recently-viewed', RecentlyViewedItemsView.as_view(), name='recently-viewed-items'),
    *router.urls,
]
