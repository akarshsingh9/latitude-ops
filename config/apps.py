from django.contrib.staticfiles.apps import StaticFilesConfig


class AppStaticFilesConfig(StaticFilesConfig):
    # static/src holds the Tailwind source (built into static/css/app.css); never publish it.
    ignore_patterns = [*StaticFilesConfig.ignore_patterns, "src"]
