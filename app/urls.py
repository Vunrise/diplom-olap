from django.urls import path

from . import views

urlpatterns = [
    path('', views.page, name='overview'),
    path('facts/', views.page, name='facts'),
    path('pivot/', views.page, name='pivot'),
    path('heatmap/', views.page, name='heatmap'),
    path('import/', views.page, name='import'),
    path('demo/<str:name>', views.demo_file, name='demo'),
    path('api/health', views.health),
]
