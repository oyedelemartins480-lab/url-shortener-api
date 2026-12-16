from django.urls import path

from links import views

urlpatterns = [
    path("api/links", views.links),
    path("api/links/<str:slug>", views.link),
    path("<str:slug>", views.follow),
]
