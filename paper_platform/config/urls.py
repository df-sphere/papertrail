from django.urls import path, re_path
from workspace import views

urlpatterns = [
    path('api/session/', views.session_view),
    path('api/login/', views.login_view),
    path('api/logout/', views.logout_view),
    path('api/account/', views.account_view),
    path('api/agents/', views.agents_view),
    path('api/agents/<uuid:agent_id>/revoke/', views.revoke_agent),
    path('api/papers/', views.papers_view),
    path('api/papers/<uuid:paper_id>/', views.paper_view),
    path('api/papers/<uuid:paper_id>/changes/', views.change_view),
    path('api/papers/<uuid:paper_id>/history/', views.history_view),
    path('api/papers/<uuid:paper_id>/compare/', views.compare_view),
    path('api/papers/<uuid:paper_id>/branches/', views.branches_view),
    path('api/papers/<uuid:paper_id>/merges/', views.merges_view),
    path('api/papers/<uuid:paper_id>/merges/<uuid:proposal_id>/', views.merge_view),
    path('api/papers/<uuid:paper_id>/members/', views.members_view),
    path('api/papers/<uuid:paper_id>/participants/', views.participants_view),
    path('api/papers/<uuid:paper_id>/export/', views.export_view),
    path('api/papers/<uuid:paper_id>/artifacts/<str:digest>/', views.artifact_view),
    path('api/papers/<uuid:paper_id>/manuscript/', views.manuscript_view),
    path('api/papers/<uuid:paper_id>/experiments/', views.experiment_view),
    path('api/papers/<uuid:paper_id>/edit/preview/', views.edit_preview_view),
    path('api/papers/<uuid:paper_id>/edit/', views.edit_paper_view),
    path('api/schema/', views.schema_view),
    re_path(r'^(?!api/).*$', views.frontend),
]
