from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from app.forms import AdminUserCreationForm

from .models import (
    BoardCard,
    BudgetGoal,
    Client,
    CompensationHistory,
    Department,
    EmployeeProfile,
    FinancialEntry,
    JobHistory,
    JobRole,
    PrivateBoardColumn,
    Project,
    Task,
    TimeEntry,
    TimeEntryTemplate,
    User,
    UserClient,
    UserDepartment,
    UserProject,
    WorkSchedule,
    Workspace,
)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    add_form = AdminUserCreationForm
    ordering = ("-created_at",)
    list_display = (
        "email",
        "first_name",
        "platform_role",
        "platform_join_date",
        "is_staff",
        "is_active",
    )
    list_filter = ("platform_role", "is_staff", "is_active")
    search_fields = ("email", "first_name", "last_name")
    readonly_fields = ("created_at", "updated_at", "last_login", "date_joined")
    filter_horizontal = ("groups", "user_permissions")
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "platform_role",
                    "password1",
                    "password2",
                ),
            },
        ),
    )
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Plataforma", {"fields": ("platform_role",)}),
        (
            "Perfil",
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "avatar",
                    "birth_date",
                    "birthday_public_in_workspace",
                    "platform_join_date",
                )
            },
        ),
        (
            "Permissões Django",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            "Estado da conta",
            {
                "fields": (
                    "is_verified",
                    "is_deleted",
                    "is_locked",
                    "is_expired",
                    "is_inactive",
                )
            },
        ),
        (
            "Datas",
            {"fields": ("last_login", "date_joined", "created_at", "updated_at")},
        ),
    )

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Workspace)
class WorkspaceAdmin(admin.ModelAdmin):
    list_display = ("workspace_name", "owner", "created_at")
    search_fields = ("workspace_name", "owner__email")


@admin.register(WorkSchedule)
class WorkScheduleAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "expected_hours_per_day", "has_fixed_days")
    list_filter = ("workspace",)


@admin.register(TimeEntryTemplate)
class TimeEntryTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "workspace",
        "use_client",
        "use_project",
        "use_task",
        "use_type",
        "use_description",
    )
    list_filter = ("workspace",)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "schedule", "template")
    list_filter = ("workspace",)
    search_fields = ("name", "workspace__workspace_name")


@admin.register(UserDepartment)
class UserDepartmentAdmin(admin.ModelAdmin):
    list_display = ("user", "workspace", "department")
    list_filter = ("workspace",)


@admin.register(EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "workspace",
        "employment_status",
        "hire_date",
        "termination_date",
        "current_job_role",
    )
    list_filter = ("workspace", "employment_status")
    search_fields = (
        "user__email",
        "workspace__workspace_name",
        "current_job_role__name",
    )
    autocomplete_fields = ("user", "workspace", "current_job_role")


@admin.register(JobHistory)
class JobHistoryAdmin(admin.ModelAdmin):
    list_display = ("employee_profile", "job_role", "start_date", "end_date")
    list_filter = ("employee_profile__workspace",)
    search_fields = ("employee_profile__user__email", "job_role__name")
    autocomplete_fields = ("employee_profile", "job_role")


@admin.register(JobRole)
class JobRoleAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "is_active", "created_at")
    list_filter = ("workspace", "is_active")
    search_fields = ("name", "description", "workspace__workspace_name")
    autocomplete_fields = ("workspace", "created_by", "updated_by")


@admin.register(CompensationHistory)
class CompensationHistoryAdmin(admin.ModelAdmin):
    list_display = (
        "employee_profile",
        "compensation_type",
        "monthly_salary",
        "hourly_rate",
        "estimated_monthly_hours",
        "start_date",
        "end_date",
    )
    list_filter = ("employee_profile__workspace", "compensation_type")
    search_fields = ("employee_profile__user__email",)
    autocomplete_fields = ("employee_profile",)


@admin.register(FinancialEntry)
class FinancialEntryAdmin(admin.ModelAdmin):
    list_display = (
        "workspace",
        "entry_kind",
        "flow_type",
        "occurred_on",
        "amount",
        "client",
        "project",
        "user",
    )
    list_filter = ("workspace", "entry_kind", "flow_type")
    search_fields = ("description", "user__email", "client__name", "project__name")
    autocomplete_fields = (
        "workspace",
        "client",
        "project",
        "user",
        "time_entry",
        "reversal_of",
        "created_by",
        "updated_by",
    )


@admin.register(BudgetGoal)
class BudgetGoalAdmin(admin.ModelAdmin):
    list_display = (
        "workspace",
        "visibility",
        "client",
        "project",
        "minimum_target_amount",
        "minimum_target_date",
        "desired_target_amount",
        "desired_target_date",
    )
    list_filter = ("workspace", "visibility")
    search_fields = ("description", "client__name", "project__name")
    autocomplete_fields = ("workspace", "client", "project", "created_by", "updated_by")


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "is_active", "created_at", "created_by")
    list_filter = ("workspace", "is_active")
    search_fields = ("name", "document", "email")
    autocomplete_fields = ("workspace", "created_by")


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "client", "workspace", "is_active", "created_at")
    list_filter = ("workspace", "is_active")
    search_fields = ("name", "client__name")
    autocomplete_fields = ("workspace", "client", "created_by")


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("name", "project", "is_active")
    list_filter = ("is_active", "project__workspace")
    search_fields = ("name", "project__name")
    autocomplete_fields = ("project",)


@admin.register(PrivateBoardColumn)
class PrivateBoardColumnAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "user", "position", "updated_at")
    list_filter = ("workspace",)
    search_fields = ("name", "user__email")
    autocomplete_fields = ("workspace", "user")


@admin.register(BoardCard)
class BoardCardAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "workspace",
        "visibility",
        "private_column",
        "position",
        "created_by",
        "updated_at",
    )
    list_filter = ("workspace", "visibility")
    search_fields = ("title", "description", "created_by__email")
    autocomplete_fields = (
        "workspace",
        "created_by",
        "updated_by",
        "private_column",
        "client",
        "project",
        "task",
        "budget_goal",
        "assigned_user",
        "assigned_department",
    )


@admin.register(UserClient)
class UserClientAdmin(admin.ModelAdmin):
    list_display = ("user", "client", "workspace")
    list_filter = ("workspace",)
    search_fields = ("user__email", "client__name")
    autocomplete_fields = ("user", "client", "workspace")


@admin.register(UserProject)
class UserProjectAdmin(admin.ModelAdmin):
    list_display = ("user", "project", "workspace")
    list_filter = ("workspace",)
    search_fields = ("user__email", "project__name")
    autocomplete_fields = ("user", "project", "workspace")


@admin.register(TimeEntry)
class TimeEntryAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "workspace",
        "department",
        "date",
        "hours",
        "is_overtime",
        "client",
        "project",
        "task",
    )
    list_filter = ("workspace", "department")
    date_hierarchy = "date"
    search_fields = ("user__email", "project__name", "client__name", "description")
    autocomplete_fields = (
        "user",
        "workspace",
        "department",
        "client",
        "project",
        "task",
    )

    def save_model(self, request, obj, form, change):
        obj.save(
            skip_access_check=request.user.is_superuser,
            financial_actor=request.user,
        )

    def delete_model(self, request, obj):
        obj.delete(financial_actor=request.user)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            obj.delete(financial_actor=request.user)
