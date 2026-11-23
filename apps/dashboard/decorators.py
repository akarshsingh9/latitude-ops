from django.contrib.auth.decorators import login_required

# Any signed-in dashboard user may view and edit Fleet and Settings: no role check on purpose.
# Users, tablets and PIN resets stay in the Django admin, which has its own staff check.
dashboard_login_required = login_required
