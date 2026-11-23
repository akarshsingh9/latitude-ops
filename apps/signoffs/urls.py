from django.urls import path

from . import views

urlpatterns = [
    path(
        "signoffs/<str:form_type>/<int:form_id>/<str:step>/",
        views.signoff_modal,
        name="signoff-modal",
    ),
]
