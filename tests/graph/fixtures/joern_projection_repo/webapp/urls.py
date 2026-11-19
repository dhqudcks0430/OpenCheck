from django.urls import path

from webapp import views

urlpatterns = [
    path("", views.index),
    path("item/<int:pk>/", views.ItemView.as_view()),
]
