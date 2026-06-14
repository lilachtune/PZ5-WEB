from django.urls import path

from . import views

urlpatterns = [
    path('', views.ticket_list, name='ticket_list'),

    path('tickets/create/', views.ticket_create, name='ticket_create'),
    path('tickets/<int:pk>/', views.ticket_detail, name='ticket_detail'),
    path('tickets/<int:pk>/edit/', views.ticket_edit, name='ticket_edit'),
    path('tickets/<int:pk>/delete/', views.ticket_delete, name='ticket_delete'),
    path('tickets/<int:pk>/status/', views.ticket_change_status, name='ticket_change_status'),
    path('tickets/<int:pk>/assign/', views.ticket_assign, name='ticket_assign'),
    path('tickets/<int:pk>/comment/<int:comment_pk>/delete/', views.comment_delete, name='comment_delete'),

    path('moderator/', views.moderator_panel, name='moderator_panel'),
]
