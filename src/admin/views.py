"""Account management through existing users table; no audit/permission tables."""

import secrets, string
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from authentication.access import role_required
from employee.leave_accrual import initialize_leave_balances

User = get_user_model()

# Different roles available on the system & their capabilities
ROLE_CAPABILITIES = [
    {
        "name": "View own timecards",
        "employee": "Yes",
        "manager": "Yes",
        "admin": "Not assigned",
    },
    {
        "name": "Submit own timecards",
        "employee": "Yes",
        "manager": "Yes",
        "admin": "Not assigned",
    },
    {
        "name": "Submit leave requests",
        "employee": "Yes",
        "manager": "Yes",
        "admin": "Not assigned",
    },
    {
        "name": "Review assigned team timecards",
        "employee": "No",
        "manager": "Yes",
        "admin": "No",
    },
    {
        "name": "Approve assigned timecards",
        "employee": "No",
        "manager": "Yes",
        "admin": "No",
    },
    {
        "name": "Manage delegations",
        "employee": "No",
        "manager": "Yes",
        "admin": "No",
    },
    {
        "name": "Create employee accounts",
        "employee": "No",
        "manager": "No",
        "admin": "Yes",
    },
    {
        "name": "Edit employee accounts",
        "employee": "No",
        "manager": "No",
        "admin": "Yes",
    },
    {
        "name": "Manage account status",
        "employee": "No",
        "manager": "No",
        "admin": "Yes",
    },
    {
        "name": "Assign employee roles",
        "employee": "No",
        "manager": "No",
        "admin": "Yes",
    },
]

# Different pages on the admin side of the application
PAGES = (
    "admin_dashboard",
    "employee_create",
    "employee_list",
    "employee_details",
    "employee_edit",
    "roles_permissions",
    "account_status_management",
    "temporary_credentials",
)


# This function retrieves an employee from the database based on an ID provided
# function logic:
#   Get the employee ID from the URL
#   if there is no employee ID return None
#   if the employee ID is not a numeric value return error.
#   return the employee if they exist or else return a 404 error
def target_from_request(request):
    raw = (
        request.GET.get("id")
        or request.POST.get("id")
        or request.POST.get("employee_id")
    )
    if not raw:
        return None
    if not raw.isdigit():
        raise ValidationError("Employee ID must be numeric.")
    return get_object_or_404(User, employee_id=int(raw))


# This function validates a manager ID and retrieves an active manager from the database.
# function logic:
#   if no manager ID was provided return None
#   if the manager ID is not a numeric value return error
#   retrive the manager with given ID, is a manger and has an active status
#   if a manager is inactive or an employee attempting to be assigned as their own manager
#   return a valid manager
def assigned_manager(raw, employee=None):
    if not raw:
        return None
    if not raw.isdigit():
        raise ValidationError("Manager ID must be numeric.")
    manager = User.objects.filter(
        employee_id=int(raw), role="manager", account_status=True
    ).first()
    if not manager or (employee and employee.pk == manager.pk):
        raise ValidationError("Select a valid active manager.")
    return manager


# This function generates a 24 length temporary password for a new user
# function logic
#   valid characters for the password
#   return the generated random 24 length password
def new_temp_password():
    chars = string.ascii_letters + string.digits + "!@#$%"
    return "".join(secrets.choice(chars) for _ in range(24))


# This function handles all admin pages and their related operations in TAMS.
# function logic:
#   allow only users with the admin role to access this function
#   check whether the requested page is supported
#   create a context dictionary containing the currently logged-in admin
#   execute the appropriate logic based on the requested page
#   process form submissions and retrieve data from the database
#   render the requested HTML template with its context
#   handle validation and database errors if an operation fails
@role_required("admin")
def page(request, page):
    if page not in PAGES:
        raise ValueError("Unsupported admin page")
    context = {"current_user": request.user}
    try:
        # This section retrieves eligible managers for the employee creation form.
        # function logic:
        #   check if the requested page is employee_create
        #   retrieve users who have the manager role and active account status
        #   sort the managers by first name and last name
        #   store the eligible managers in the context
        #   display these managers in the employee creation form
        if page == "employee_create":
            context["eligible_managers"] = User.objects.filter(
                role="manager", account_status=True
            ).order_by("first_name", "last_name")

        # This section validates employee information and creates a new employee account.
        # function logic:
        #   check if the employee_create form was submitted using POST
        #   retrieve the employee's personal details, role, employment type and manager ID
        #   preserve submitted form values if validation fails
        #   ensure first name and last name are provided and do not exceed 255 characters
        #   ensure employee ID is numeric and within the supported database range
        #   validate the corporate email and check field length limits
        #   ensure the selected role and employment type are valid
        #   check that employee ID and corporate email are not already registered
        #   validate the selected manager using assigned_manager()
        #   require an assigned manager when creating an employee-role account
        #   generate a temporary password using new_temp_password()
        #   create the user account inside a database transaction
        #   mark the account as active and require a password change
        #   store the temporary credentials in the session for one-time display
        #   redirect to the temporary credentials page
        if page == "employee_create" and request.method == "POST":

            data = request.POST

            first = data.get("first_name", "").strip()
            last = data.get("last_name", "").strip()
            eid = data.get("employee_id", "").strip()
            email = data.get("corporate_email", "").strip().lower()
            contact = data.get("contact_number", "").strip()
            role = data.get("role", "").strip()
            kind = data.get("employment_type", "").strip()
            raw_manager = data.get("manager_id", "").strip()

            # Preserve entered values if validation fails.
            context["form_data"] = data

            if not first or not last:
                raise ValidationError("First name and last name are required.")

            if len(first) > 255 or len(last) > 255:
                raise ValidationError("Names cannot exceed 255 characters.")

            if not eid.isdigit():
                raise ValidationError("Employee ID must contain only numbers.")

            employee_id = int(eid)

            if employee_id <= 0 or employee_id > 9223372036854775807:
                raise ValidationError("Employee ID is outside the supported range.")

            from django.core.validators import validate_email

            validate_email(email)

            if len(email) > 254:
                raise ValidationError("Email cannot exceed 254 characters.")

            if len(contact) > 255:
                raise ValidationError("Contact number cannot exceed 255 characters.")

            if role not in ("employee", "manager", "admin"):
                raise ValidationError("Select a valid TAMS role.")

            if kind not in ("permanent", "temporary"):
                raise ValidationError("Select a valid employment type.")

            if User.objects.filter(employee_id=employee_id).exists():
                raise ValidationError("This Employee ID already exists.")

            if User.objects.filter(email__iexact=email).exists():
                raise ValidationError("This corporate email already exists.")

            # The existing helper verifies that the
            # selected manager is active and has
            # the manager role.
            manager = assigned_manager(raw_manager)

            # Employees require an assigned manager
            # for the existing timecard approval flow.
            if role == "employee" and manager is None:
                raise ValidationError("Select an assigned manager for this employee.")

            password = new_temp_password()

            with transaction.atomic():

                employee = User.objects.create_user(
                    email=email,
                    employee_id=employee_id,
                    password=password,
                    first_name=first,
                    last_name=last,
                    contact_number=contact or None,
                    role=role,
                    employement_type=kind,
                    manager=manager,
                    account_status=True,
                    must_change_password=True,
                )
                # This function automatically assigns initial leave balances.
                # function logic:
                #   retrieve leave types from the configured leave policy
                #   create initial balances for the newly created employee
                #   initialize used leave hours to zero
                #   ensure account creation and balance allocation succeed together
                if role in ("employee", "manager"):
                    initialize_leave_balances(employee)

            # The temporary password is not stored
            # in plaintext in the users table.
            # The existing credentials page displays
            # it from the session once.
            request.session["new_account_credentials"] = {
                "employee_id": employee.employee_id,
                "email": email,
                "temporary_password": password,
            }

            return redirect("tams_admin:temporary_credentials")

        # This section updates an existing employee's account information.
        # function logic:
        #   check if the employee_edit form was submitted using POST
        #   retrieve the employee using target_from_request()
        #   return an error if no employee was selected
        #   validate the new role and corporate email
        #   prevent an administrator from removing their own admin role
        #   prevent removing the last active administrator
        #   prevent changing a manager's role while they have active direct reports
        #   check that the corporate email is not assigned to another employee
        #   update the employee's name, email, role and employment type
        #   validate and update the assigned manager
        #   update the contact number
        #   save the changes to the database
        #   redirect to the employee details page
        if page == "employee_edit" and request.method == "POST":
            obj = target_from_request(request)
            if obj is None:
                raise ValidationError("Choose an employee.")
            role = request.POST.get("role", "")
            email = request.POST.get("corporate_email", "").strip().lower()
            if (
                role not in ("employee", "manager", "admin")
                or not email
                or "@" not in email
            ):
                raise ValidationError("Invalid role or email.")
            if obj.pk == request.user.pk and role != "admin":
                raise ValidationError("Cannot demote your own account.")
            if (
                obj.role == "admin"
                and role != "admin"
                and not User.objects.filter(role="admin", account_status=True)
                .exclude(pk=obj.pk)
                .exists()
            ):
                raise ValidationError("Cannot demote last active admin.")
            if (
                obj.role == "manager"
                and role != "manager"
                and User.objects.filter(manager=obj, account_status=True).exists()
            ):
                raise ValidationError("Reassign direct reports first.")
            if User.objects.filter(email__iexact=email).exclude(pk=obj.pk).exists():
                raise ValidationError("Email already exists.")
            obj.first_name = request.POST.get("first_name", "").strip()
            obj.last_name = request.POST.get("last_name", "").strip()
            obj.email = email
            obj.role = role
            obj.employement_type = request.POST.get("employment_type") or None
            obj.manager = assigned_manager(
                request.POST.get("manager_id", "").strip(), obj
            )
            obj.contact_number = request.POST.get("contact_number") or None
            obj.save(
                update_fields=[
                    "first_name",
                    "last_name",
                    "email",
                    "role",
                    "employement_type",
                    "manager",
                    "contact_number",
                ]
            )
            return redirect("tams_admin:employee_details_with_id", pk=obj.employee_id)

        # This section activates or deactivates an employee account.
        # function logic:
        #   check if the account_status_management form was submitted using POST
        #   retrieve the selected employee account
        #   return an error if no employee was selected
        #   retrieve the new account status, reason and confirmation
        #   validate that the status is active or inactive
        #   require a reason and confirmation before proceeding
        #   convert the selected status into a Boolean value
        #   prevent an administrator from deactivating their own account
        #   prevent deactivating the last active administrator
        #   prevent deactivating a manager with active direct reports
        #   reject the request if the account already has the selected status
        #   update the account status inside a database transaction
        #   display a success message
        #   redirect to the account status management page
        if page == "account_status_management" and request.method == "POST":

            employee = target_from_request(request)

            if employee is None:
                raise ValidationError("Please select an employee account.")

            new_status = request.POST.get("new_status", "").strip()

            reason = request.POST.get("reason", "").strip()

            confirmation = request.POST.get("confirm_change", "")

            if new_status not in ("active", "inactive"):
                raise ValidationError("Please select a valid account status.")

            if not reason:
                raise ValidationError("A reason for the status change is required.")

            if confirmation != "yes":
                raise ValidationError("You must confirm the status change.")

            activate = new_status == "active"

            # Prevent administrators from disabling themselves
            if employee.pk == request.user.pk and not activate:
                raise ValidationError("You cannot deactivate your own account.")

            # Protect the last active administrator
            if (
                employee.role == "admin"
                and not activate
                and employee.account_status
                and not User.objects.filter(role="admin", account_status=True)
                .exclude(pk=employee.pk)
                .exists()
            ):
                raise ValidationError(
                    "Cannot deactivate the last active administrator."
                )

            # Protect manager reporting relationships
            if (
                employee.role == "manager"
                and not activate
                and User.objects.filter(manager=employee, account_status=True).exists()
            ):
                raise ValidationError(
                    "Reassign active direct reports before deactivating this manager."
                )

            # Avoid unnecessary database updates
            if employee.account_status == activate:
                raise ValidationError(
                    "The employee already has the selected account status."
                )

            with transaction.atomic():
                employee.account_status = activate
                employee.save(update_fields=["account_status"])

            messages.success(request, "Account status updated successfully.")

            return redirect("tams_admin:account_status_management")

        # This section changes an employee's system role.
        # function logic:
        #   check if the roles_permissions form was submitted using POST
        #   retrieve the employee ID, new role, reason and confirmation
        #   ensure the employee ID is numeric
        #   validate that the new role is employee, manager or admin
        #   require a reason and confirmation for the role change
        #   start a database transaction
        #   retrieve and lock the selected employee record
        #   prevent an administrator from removing their own admin role
        #   prevent removing the last active administrator
        #   prevent changing a manager's role while they have active direct reports
        #   reject the request if the employee already has the selected role
        #   update and save the employee's role
        #   display a success message
        #   redirect to the roles and permissions page
        if page == "roles_permissions" and request.method == "POST":

            employee_id = request.POST.get("employee_id", "").strip()

            new_role = request.POST.get("new_role", "").strip()

            reason = request.POST.get("reason", "").strip()

            confirmation = request.POST.get("confirm_change", "")

            if not employee_id.isdigit():
                raise ValidationError("Please select a valid employee.")

            if new_role not in ("employee", "manager", "admin"):
                raise ValidationError("Please select a valid role.")

            if not reason:
                raise ValidationError("A reason for the role change is required.")

            if confirmation != "yes":
                raise ValidationError("Please confirm the role change.")

            with transaction.atomic():

                employee = get_object_or_404(
                    User.objects.select_for_update(), employee_id=int(employee_id)
                )

                # Prevent removing own administrator role
                if employee.pk == request.user.pk and new_role != "admin":
                    raise ValidationError(
                        "You cannot remove your own administrator role."
                    )

                # Protect last active administrator
                if (
                    employee.role == "admin"
                    and new_role != "admin"
                    and employee.account_status
                    and not User.objects.filter(role="admin", account_status=True)
                    .exclude(pk=employee.pk)
                    .exists()
                ):
                    raise ValidationError(
                        "Cannot remove the last active administrator."
                    )

                # Prevent changing a manager who has active reports
                if (
                    employee.role == "manager"
                    and new_role != "manager"
                    and User.objects.filter(
                        manager=employee, account_status=True
                    ).exists()
                ):
                    raise ValidationError(
                        "Reassign active direct reports before changing this manager role."
                    )

                if employee.role == new_role:
                    raise ValidationError(
                        "This employee already has the selected role."
                    )

                employee.role = new_role

                employee.save(update_fields=["role"])

            messages.success(request, "Employee role updated successfully.")

            return redirect("tams_admin:roles_permissions")

        # This section retrieves temporary login credentials for a newly created account.
        # function logic:
        #   check if the requested page is temporary_credentials
        #   retrieve the temporary credentials stored in the session
        #   remove the credentials from the session after retrieving them
        #   store the credentials in the context for display
        if page == "temporary_credentials":
            context["credentials"] = request.session.pop(
                "new_account_credentials", None
            )

        # This section retrieves account statistics for the admin dashboard.
        # function logic:
        #   check if the requested page is admin_dashboard
        #   retrieve the current date
        #   count all active user accounts
        #   count accounts created during the current month
        #   count users who are required to change their passwords
        #   set unavailable login and password expiry statistics to None
        #   set recent audit records to an empty list because no audit table exists
        #   store all statistics in the context for the dashboard
        if page == "admin_dashboard":
            today = timezone.localdate()

            active_accounts = User.objects.filter(account_status=True).count()

            created_this_month = User.objects.filter(
                created_at__year=today.year, created_at__month=today.month
            ).count()

            password_change_required = User.objects.filter(
                must_change_password=True
            ).count()

            context.update(
                {
                    "active_accounts": active_accounts,
                    "created_this_month": created_this_month,
                    # No last-login history in the users model.
                    "never_logged_in": None,
                    # No temporary-password expiry timestamp.
                    "expired_temporary_passwords": None,
                    # Useful additional metric supported by the DB.
                    "password_change_required": password_change_required,
                    # No account audit table is available.
                    "recent_audits": [],
                }
            )

        # This section retrieves and filters employee accounts for the employee list page.
        # function logic:
        #   check if the requested page is employee_list
        #   retrieve employee records and their assigned managers
        #   sort employees by employee ID
        #   retrieve search, account status and role filters from the URL
        #   filter employees by first name, last name or email if a search is provided
        #   include employee ID in the search if the search value is numeric
        #   filter employees by the selected system role
        #   filter employees by active or inactive account status
        #   retrieve up to 150 matching employee records
        #   calculate total accounts, active accounts and matching results
        #   store employee records and selected filters in the context
        if page == "employee_list":

            qs = User.objects.select_related("manager").order_by("employee_id")

            search = request.GET.get("search", "").strip()
            status = request.GET.get("status", "all")
            role = request.GET.get("role", "all")

            if search:
                search_filter = (
                    Q(first_name__icontains=search)
                    | Q(last_name__icontains=search)
                    | Q(email__icontains=search)
                )

                # Search employee ID when numeric.
                if search.isdigit():
                    search_filter |= Q(employee_id=int(search))

                qs = qs.filter(search_filter)

            if role in ("employee", "manager", "admin"):
                qs = qs.filter(role=role)

            if status == "active":
                qs = qs.filter(account_status=True)

            elif status == "inactive":
                qs = qs.filter(account_status=False)

            context.update(
                {
                    "employees": qs[:150],
                    "employee_count": User.objects.count(),
                    "active_count": User.objects.filter(account_status=True).count(),
                    "search": search,
                    "selected_status": status,
                    "selected_role": role,
                    "result_count": qs.count(),
                }
            )

        # This section retrieves an employee's information for viewing or editing.
        # function logic:
        #   check if the requested page is employee_details or employee_edit
        #   retrieve the selected employee using target_from_request()
        #   store the employee information in the context
        #   set employee_profile to None
        #   retrieve the employee's assigned manager if an employee was found
        #   if editing an employee retrieve all active managers
        #   exclude the selected employee from the eligible managers list
        #   sort eligible managers by first name and last name
        #   store the employee's currently assigned manager ID in the context
        if page in ("employee_details", "employee_edit"):

            employee = target_from_request(request)

            context["employee"] = employee
            context["employee_profile"] = None

            if employee:
                context["assigned_manager"] = employee.manager
            else:
                context["assigned_manager"] = None

            if page == "employee_edit" and employee:
                context["eligible_managers"] = (
                    User.objects.filter(role="manager", account_status=True)
                    .exclude(pk=employee.pk)
                    .order_by("first_name", "last_name")
                )

                context["selected_manager_id"] = employee.manager_id or ""

        # This section retrieves employee and role information for the roles and permissions page.
        # function logic:
        #   check if the requested page is roles_permissions
        #   retrieve the predefined role capabilities
        #   store the role capabilities in the context
        #   retrieve all employees from the database
        #   sort employees by first name and last name
        #   store the employee list in the context
        if page == "roles_permissions":

            context["role_capabilities"] = ROLE_CAPABILITIES

            context["employees"] = User.objects.order_by("first_name", "last_name")

        # This section retrieves employee accounts for the account status management page.
        # function logic:
        #   check if the requested page is account_status_management
        #   initialize recent audit records as an empty list
        #   retrieve the selected employee ID from the URL
        #   initialize the selected employee as None
        #   if an employee ID is provided verify that it is numeric
        #   retrieve the employee account using the provided ID
        #   return an error if the employee account does not exist
        #   store the selected employee in the context
        #   retrieve all employees sorted by first name and last name
        #   store the employee list in the context
        if page == "account_status_management":

            context["recent_audits"] = []

            employee_id = request.GET.get("id", "").strip()

            selected_employee = None

            if employee_id:
                if not employee_id.isdigit():
                    raise ValidationError("Employee ID must be numeric.")

                selected_employee = User.objects.filter(
                    employee_id=int(employee_id)
                ).first()

                if selected_employee is None:
                    raise ValidationError("Employee account not found.")

            context["selected_employee"] = selected_employee

            context["employees"] = User.objects.order_by("first_name", "last_name")

        response = render(request, f"{page}.html", context)

        if page == "temporary_credentials":
            response["Cache-Control"] = "no-store, no-cache, private, max-age=0"
            response["Pragma"] = "no-cache"
            response["Expires"] = "0"

        return response
    # This section handles validation, value and database integrity errors.
    # function logic:
    #   catch ValidationError, ValueError and IntegrityError exceptions
    #   if a validation error occurs retrieve its error messages
    #   if a database integrity error occurs display an account creation or update error
    #   otherwise convert the error into a readable message
    #   store the error message in the context
    #   restore additional page information required to display the form
    #   render the requested page again with HTTP status 400
    except (ValidationError, ValueError, IntegrityError) as exc:
        if isinstance(exc, ValidationError):
            context["error"] = " ".join(exc.messages)
        elif isinstance(exc, IntegrityError):
            context["error"] = (
                "The account could not be created or updated. "
                "Check for duplicate employee IDs or emails."
            )
        else:
            context["error"] = str(exc)

        if page == "employee_edit":
            employee = target_from_request(request)

            context["employee"] = employee

            if employee:
                context["eligible_managers"] = (
                    User.objects.filter(role="manager", account_status=True)
                    .exclude(pk=employee.pk)
                    .order_by("first_name", "last_name")
                )

                context["selected_manager_id"] = employee.manager_id or ""

        if page == "account_status_management":

            context["employees"] = User.objects.order_by("first_name", "last_name")

            raw_id = request.GET.get("id") or request.POST.get("employee_id", "")

            context["selected_employee"] = (
                User.objects.filter(employee_id=int(raw_id)).first()
                if raw_id.isdigit()
                else None
            )

        if page == "roles_permissions":

            context["role_capabilities"] = ROLE_CAPABILITIES

            context["employees"] = User.objects.order_by("first_name", "last_name")

        return render(request, f"{page}.html", context, status=400)


# This function creates a view handler for a specific admin page.
# function logic:
#   accept the name of the admin page
#   create an inner handler function that receives an HTTP request
#   call the main page() function with the request and page name
#   assign a unique function name to the handler
#   return the handler function for use in Django URL routing
def make_view(name):
    def handler(request):
        return page(request, name)

    handler.__name__ = f"{name}_view"
    return handler


# This function handles admin pages that require a specific employee ID.
# function logic:
#   allow only users with the admin role to access this function
#   receive the HTTP request, page name and employee ID from the URL
#   create a modifiable copy of the GET parameters
#   add the employee ID to the GET parameters using the key "id"
#   call the main page() function with the request and page name
#   return the response generated by the main page() function
@role_required("admin")
def page_with_id(request, name, pk):
    request.GET = request.GET.copy()
    request.GET["id"] = str(pk)
    return page(request, name)
