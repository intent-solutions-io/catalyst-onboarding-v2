from django.urls import path

from . import views

app_name = "provisioning"
urlpatterns = [
    # Before the token route: a real token is 43 characters, so neither path can be one.
    path("new-password/", views.new_password, name="new_password"),
    path("new-password/sent/", views.new_password_sent, name="new_password_sent"),
    path("<str:token>/", views.setup, name="setup"),  # applications.links.SETUP_PATH
]
