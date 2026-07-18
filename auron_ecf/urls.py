"""
URL configuration for auron_ecf project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from ecf_api import frontend_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('ecf_api.urls')),
    path('login/', frontend_views.login_view, name='login'),
    path('', frontend_views.dashboard_view, name='home'),
    path('ui/dashboard/', frontend_views.dashboard_view, name='ui_dashboard'),
    path('ui/certificados/', frontend_views.certificados_view, name='ui_certificados'),
    path('ui/historial/', frontend_views.historial_view, name='ui_historial'),
    path('ui/alertas/', frontend_views.alertas_view, name='ui_alertas'),
]
