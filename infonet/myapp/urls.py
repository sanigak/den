from django.urls import include, path, register_converter
from .converters import RecordIdConverter

register_converter(RecordIdConverter, "record")
from . import home_control, home_discovery, home_library, home_lighting, views, workouts
from . import home_debug, home_devices, home_outputs, home_overview, tv

fitness_patterns = [
    path('', workouts.dashboard, name='workouts'),
    path('form/<slug:key>/', workouts.form_guide, name='workout_form'),
    path('start/', workouts.start, name='workout_start'),
    path('<record:workout_id>/', workouts.update, name='workout_update'),
    path('history/', workouts.history, name='workout_history'),
    path('history/share/', workouts.share_wins, name='workout_share_wins'),
]

urlpatterns = [
    path('tv/', tv.player, name='tv'),
    path('tv/program/', tv.program, name='tv_program'),
    path('tv/library/', tv.library, name='tv_library'),
    path('', views.index, name='index'),
    path('about/', views.about, name='about'),
    path('services/', views.services, name='services'),
    path('contact/', views.contact, name='contact'),

    path('fitness/', include(fitness_patterns)),
    path('workouts/', include((fitness_patterns, 'legacy_workouts'))),
    path('control/', home_control.dashboard, name='control'),
    path('control/action/', home_control.control, name='control_action'),
    path('control/lighting/', home_lighting.lighting, name='control_lighting'),
    path('control/lighting/preview/', home_lighting.preview, name='control_preview'),
    path('control/lighting/status/', home_lighting.status, name='control_status'),
    path('control/listener/', home_control.listener, name='control_listener'),
    path('control/output/', home_outputs.receiver, name='control_output'),
    path('control/phone/', home_control.phone_setup, name='control_phone'),
    path('control/phone/android/', home_control.phone_android, name='control_phone_android'),
    path('control/phone/<record:number>/<slug:report>/', home_control.phone_report, name='control_phone_report'),
    path('control/hue/', home_control.hue, name='control_hue'),
    path('control/admin/', home_control.console, name='control_admin'),
    path('control/admin/overview/', home_control.admin_only(home_overview.overview), name='control_overview'),
    path('control/admin/overview/status/', home_control.admin_only(home_overview.status), name='control_overview_status'),
    path('control/admin/checks/', home_control.admin_only(home_outputs.checks), name='control_checks'),
    path('control/admin/outputs/', home_control.admin_only(home_outputs.outputs), name='control_outputs'),
    path('control/admin/devices/', home_control.admin_only(home_devices.inventory), name='control_devices'),
    path('control/admin/devices/new/', home_control.admin_only(home_devices.editor), name='control_device_new'),
    path('control/admin/devices/<record:number>/', home_control.admin_only(home_devices.editor), name='control_device'),
    path('control/admin/diagnostics/', home_control.admin_only(home_debug.diagnostics), name='control_diagnostics'),
    path('control/admin/room-status/', home_control.room_status, name='control_room_status'),
    path('control/admin/lights/', home_discovery.discovery, name='control_discovery'),
    path('control/admin/configure/', home_control.configure, name='control_configure'),
    path('control/admin/library/', home_control.admin_only(home_library.library), name='control_library'),
    path('control/admin/scenes/new/', home_control.scene_editor, name='control_scene_new'),
    path('control/admin/scenes/<record:number>/', home_control.scene_editor, name='control_scene_edit'),
    path('control/admin/rules/new/', home_control.rule_editor, name='control_rule_new'),
    path('control/admin/rules/<record:number>/', home_control.rule_editor, name='control_rule_edit'),
    path('control/admin/rules/<record:number>/test/', home_control.simulate, name='control_simulate'),

    # Household projects
    path('projects/', views.household_projects, name='household_projects'),
    path('projects/<record:project_id>/', views.project_detail, name='project_detail'),
    path('projects/<record:project_id>/comments/', views.project_add_comment, name='project_add_comment'),
    path('projects/<record:project_id>/edit/', views.household_projects, name='project_edit'),
    path('projects/<record:project_id>/completion/', views.project_set_completion, name='project_set_completion'),
    path('projects/<record:project_id>/delete/', views.project_delete, name='project_delete'),

    # Shopping List
    path('shopping/', views.shopping_list, name='shopping_list'),
    path('shopping/delete/<record:item_id>/', views.shopping_delete, name='shopping_delete'),
    path('shopping/<record:item_id>/category/', views.shopping_category, name='shopping_category'),
    path('shopping/download/', views.shopping_download, name='shopping_download'),
    path('shopping/clear/', views.shopping_clear, name='shopping_clear'),
    path('shopping/download-and-clear/', views.shopping_download_and_clear, name='shopping_download_and_clear'),
    path('shopping/smart-export/', views.shopping_smart_export, name='shopping_smart_export'),

    # Recipes
    path('recipes/', views.recipe_list, name='recipe_list'),
    path('recipes/add/', views.recipe_create, name='recipe_create'),
    path('recipes/<record:recipe_id>/edit/', views.recipe_edit, name='recipe_edit'),
    path('recipes/<record:recipe_id>/delete/', views.recipe_delete, name='recipe_delete'),

    # Meal Planner
    path('planner/', views.meal_calendar, name='meal_calendar'),
    path('planner/clear/', views.meal_clear, name='meal_clear'),
    path('planner/regenerate/', views.meal_regenerate, name='meal_regenerate'),
    path('planner/swap/', views.meal_swap, name='meal_swap'),
    path('planner/skip/', views.meal_skip, name='meal_skip'),
    path('planner/add-to-shopping/', views.meal_add_to_shopping, name='meal_add_to_shopping'),
]
