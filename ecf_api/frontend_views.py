from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect


@login_required
def dashboard_view(request):
    return render(request, "dashboard.html")


@login_required
def certificados_view(request):
    return render(request, "certificados.html")


@login_required
def historial_view(request):
    return render(request, "historial.html")


@login_required
def alertas_view(request):
    return render(request, "alertas.html")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")
    return render(request, "login.html")
