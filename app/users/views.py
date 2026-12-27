from flask import Blueprint, render_template, redirect, url_for, request, flash, abort, current_app, jsonify, session
from app import db
from flask_login import login_required, current_user, logout_user
from app.models import Employee
from app.users.forms import UpdatePasswordForm, UpdateProfileInformationForm
from datetime import datetime
from app.utils.two_factor import (
    build_otpauth_uri,
    verify_totp_code,
    generate_qr_code_base64,
    generate_totp_secret,
    normalize_two_factor_setup_details,
)
from dateutil.relativedelta import relativedelta
import os, string, secrets, re
from app.utils.email_utils import queue_email
from app.utils.settings_utils import get_org_settings
from werkzeug.utils import secure_filename
import time

users_bp = Blueprint('users', __name__, template_folder='templates')

PROFILE_STATE_CHOICES = [
    ("", "Select province or territory"),
    ("AB", "Alberta"), ("BC", "British Columbia"), ("MB", "Manitoba"),
    ("NB", "New Brunswick"), ("NL", "Newfoundland and Labrador"),
    ("NS", "Nova Scotia"), ("ON", "Ontario"), ("PE", "Prince Edward Island"),
    ("QC", "Quebec"), ("SK", "Saskatchewan"), ("NT", "Northwest Territories"),
    ("NU", "Nunavut"), ("YT", "Yukon")
]


@users_bp.route('/theme', methods=['POST'])
@login_required
def update_theme():
    preference = request.form.get('theme_preference', '').strip().lower()
    if preference not in ('system', 'light', 'dark'):
        return jsonify({'error': 'Invalid theme preference.'}), 400

    current_user.theme_preference = preference
    db.session.commit()
    return jsonify({'theme_preference': preference})


@users_bp.route('/color-scheme', methods=['POST'])
@login_required
def update_color_scheme():
    scheme = request.form.get('color_scheme', '').strip().lower()
    allowed = ('blue', 'peach-milk', 'sky-sorbet', 'mint-cream', 'lavender-haze', 'butter-blush', 'terracotta-table', 'clay-oat', 'olive-grove', 'desert-dusk', 'walnut-study')
    if scheme not in allowed:
        return jsonify({'error': 'Invalid color scheme.'}), 400

    current_user.color_scheme_preference = scheme
    db.session.commit()
    return jsonify({'color_scheme': scheme})





@users_bp.route('/list', methods=['GET','POST'])
@login_required
def list_users():
    # Only admin and super can list/manage users
    if current_user.is_authenticated and current_user.user_type in ['admin', 'super']:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)
        q = request.args.get('q', '').strip()
        query = Employee.query.filter(
            ~((Employee.user_type == 'super') | (Employee.email == current_user.email) | (Employee.failed_attempt <= -5 ))
        )
        if q:
            search_pattern = f"%{q}%"
            full_name = Employee.firstname + ' ' + db.func.coalesce(Employee.lastname, '')
            query = query.filter(
                db.or_(
                    full_name.ilike(search_pattern),
                    Employee.firstname.ilike(search_pattern),
                    Employee.lastname.ilike(search_pattern),
                    Employee.user_type.ilike(search_pattern),
                    Employee.position.ilike(search_pattern)
                )
            )
        users_pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        settings = get_org_settings()
        return render_template(
            'list_user.html',
            users=users_pagination.items,
            pagination=users_pagination,
            per_page=per_page,
            org_name=settings['org_name']
        )
    else:
        abort(403)
    

@users_bp.route('/lock/<int:id>', methods=['POST'])
@login_required
def lock_user(id):
    if current_user.is_authenticated and current_user.user_type in ['admin', 'super']:
        employee = Employee.query.get_or_404(id)
        employee.locked_until = datetime.now() + relativedelta(years=1000)
        employee.failed_attempt = -2
        db.session.commit()
        flash("User account locked.", "success")
        return redirect(url_for('users.list_users'))
    else:
        abort(403)


@users_bp.route('/unlock/<int:id>', methods=['POST'])
@login_required
def unlock_user(id):
    if current_user.is_authenticated and current_user.user_type in ['admin', 'super']:
        employee = Employee.query.get_or_404(id)
        employee.locked_until = None
        employee.failed_attempt = 0
        db.session.commit()
        flash("User account unlocked.","success")
        return redirect(url_for('users.list_users'))
    else:
        abort(403)


@users_bp.route('/promote/<int:id>', methods=['POST'])
@login_required
def promote_user(id):
    if current_user.is_authenticated and current_user.user_type in ['admin', 'super']:
        employee = Employee.query.get_or_404(id)
        # Keep track of the previous role
        previous_role = employee.user_type
        employee.user_type = "admin"
        if previous_role != employee.user_type:
            db.session.commit()
            flash(f"User account promoted from {previous_role.capitalize()} to Admin.", "success")
        else:
            flash(f"User's role is already Admin.", "info")
        return redirect(url_for('users.list_users'))
    else:
        abort(403)


@users_bp.route('/demote/<int:id>', methods=['POST'])
@login_required
def demote_user(id):
    if current_user.is_authenticated and current_user.user_type in ['admin', 'super']:
        employee = Employee.query.get_or_404(id)
        
        # Store previous role and position
        previous_role = employee.user_type
        
        # Determine new role based on position
        if employee.position == 'Administrator':
            employee.user_type = 'admin'
        elif employee.position == 'Behaviour Analyst':
            employee.user_type = 'supervisor'
        else:
            employee.user_type = 'therapist'
            
        # Only commit and show message if role actually changed
        if previous_role != employee.user_type:
            db.session.commit()
            flash(f"User account demoted from {previous_role.capitalize()} to {employee.user_type.capitalize()}.", 'success')
        else:
            flash(f"User's role already matches their position ({employee.user_type.capitalize()}).", 'info')
            
        return redirect(url_for('users.list_users'))
    else:
        abort(403)


@users_bp.route('/send_activation/<int:id>', methods=['POST'])
@login_required
def send_activation_email(id):
    if current_user.is_authenticated and current_user.user_type in ['admin', 'super']:
        employee = Employee.query.get_or_404(id)
        settings = get_org_settings()
        
        # Generate activation email content
        subject = f"Account Activation - {settings['org_name']}"
        body_html = render_template('email/activation_email.html', 
                                  firstname=employee.firstname,
                                  activation_key=employee.activation_key,
                                  org_name=settings['org_name'])
        body_text = render_template('email/activation_email.txt',
                                  firstname=employee.firstname,
                                  activation_key=employee.activation_key,
                                  org_name=settings['org_name'])
        
        # Send email
        success = queue_email(
            subject=subject,
            recipients=[employee.email],
            body_text=body_text,
            body_html=body_html
        )
        
        if success:
            flash(f"Activation email sent to {employee.email}.", "success")
        else:
            flash(f"Failed to send activation email to {employee.email}.", "danger")
            
        return redirect(url_for('users.list_users'))
    else:
        abort(403)


@users_bp.route('/reset_2fa/<int:id>', methods=['POST'])
@login_required
def reset_2fa(id):
    if current_user.is_authenticated and current_user.user_type in ['admin', 'super']:
        employee = Employee.query.get_or_404(id)
        employee.disable_two_factor()
        db.session.commit()
        flash(f"Two-factor authentication has been reset for {employee.firstname} {employee.lastname}. They can set it up again on their next login.", "success")
        return redirect(url_for('users.list_users'))
    else:
        abort(403)


@users_bp.route('/update_profile', methods=['GET', 'POST'])
@login_required
def update_profile():
    if current_user.is_authenticated:
        form = UpdatePasswordForm()
        profile_form = UpdateProfileInformationForm(obj=current_user)
        profile_form.state.choices = PROFILE_STATE_CHOICES
        if form.validate_on_submit():
            action = request.form.get('action')
            if action == 'update_color_scheme':
                scheme = request.form.get('color_scheme', '').strip().lower()
                allowed = ('blue', 'peach-milk', 'sky-sorbet', 'mint-cream', 'lavender-haze', 'butter-blush', 'terracotta-table', 'clay-oat', 'olive-grove', 'desert-dusk', 'walnut-study')
                if scheme not in allowed:
                    flash('Please select a valid color scheme.', 'danger')
                else:
                    current_user.color_scheme_preference = scheme
                    db.session.commit()
                    flash('Your color scheme has been updated.', 'success')
                return redirect(url_for('users.update_profile'))
            if action == 'update_2fa':
                session['two_factor_update_old_secret'] = current_user.two_factor_secret
                session['two_factor_update_old_enabled'] = current_user.two_factor_enabled
                current_user.two_factor_secret = generate_totp_secret()
                current_user.two_factor_enabled = True
                db.session.commit()
                flash('Scan the new QR code and verify it to update 2FA for another device.', 'info')
                return redirect(url_for('users.update_profile', update_2fa='1') + '#two-factor-auth')
            if action == 'cancel_2fa_update':
                old_secret = session.pop('two_factor_update_old_secret', None)
                old_enabled = session.pop('two_factor_update_old_enabled', True)
                current_user.two_factor_secret = old_secret
                current_user.two_factor_enabled = bool(old_enabled)
                db.session.commit()
                flash('Two-factor authentication update cancelled.', 'info')
                return redirect(url_for('users.update_profile') + '#two-factor-auth')
            if action == 'update_theme':
                preference = request.form.get('theme_preference', '').strip().lower()
                scheme = request.form.get('color_scheme', '').strip().lower()
                allowed_schemes = ('blue', 'peach-milk', 'sky-sorbet', 'mint-cream', 'lavender-haze', 'butter-blush', 'terracotta-table', 'clay-oat', 'olive-grove', 'desert-dusk', 'walnut-study')
                if preference not in ('system', 'light', 'dark'):
                    flash('Please select a valid theme.', 'danger')
                else:
                    current_user.theme_preference = preference
                    if scheme in allowed_schemes:
                        current_user.color_scheme_preference = scheme
                    db.session.commit()
                    flash('Your theme preference has been updated.', 'success')
                return redirect(url_for('users.update_profile'))
            if action == 'update_information':
                if profile_form.validate_on_submit():
                    current_user.cell = re.sub(r'\D', '', profile_form.cell.data or '')
                    current_user.address1 = (profile_form.address1.data or '').strip().title()
                    current_user.address2 = (profile_form.address2.data or '').strip().title()
                    current_user.city = (profile_form.city.data or '').strip().title()
                    current_user.state = profile_form.state.data or None
                    current_user.zipcode = (profile_form.zipcode.data or '').strip().upper()
                    db.session.commit()
                    flash('Your profile information has been updated.', 'success')
                    return redirect(url_for('users.update_profile'))
            elif action == 'update_picture':
                file_field = form.profile_pic.data
                if file_field and getattr(file_field, 'filename', None):
                    try:
                        orig_name = secure_filename(file_field.filename)
                        if orig_name:
                            # remember previous pic so we can remove it after successful save
                            prev_pic = current_user.profile_pic
                            ext = orig_name.rsplit('.', 1)[-1].lower()
                            filename = f"user_{current_user.id}_{int(time.time())}.{ext}"
                            folder = current_app.config.get('PROFILE_PIC_FOLDER')
                            os.makedirs(folder, exist_ok=True)
                            dest = os.path.join(folder, filename)
                            file_field.save(dest)
                            rel_path = os.path.join('data', 'profile_pic', filename).replace('\\', '/')
                            current_user.profile_pic = rel_path
                            db.session.commit()
                            # remove previous file if it exists and is different
                            try:
                                if prev_pic:
                                    prev_basename = prev_pic.split('/')[-1]
                                    if prev_basename and prev_basename != filename:
                                        prev_path = os.path.join(folder, prev_basename)
                                        if os.path.exists(prev_path):
                                            os.remove(prev_path)
                            except Exception:
                                pass
                            flash('Profile picture updated.', 'success')
                            return redirect(url_for('users.update_profile'))
                    except Exception:
                        flash('Could not save profile picture; please try again.', 'warning')
                else:
                    flash('No file selected to upload.', 'warning')

            elif action == 'enable_2fa':
                try:
                    authenticator_app, device_name = normalize_two_factor_setup_details(
                        request.form.get('two_factor_authenticator_app'),
                        request.form.get('two_factor_device_name'),
                    )
                except ValueError as error:
                    flash(str(error), 'danger')
                    return redirect(url_for('users.update_profile', update_2fa='1') + '#two-factor-auth')

                code = request.form.get('two_factor_code', '').strip()
                if not code:
                    flash('Please enter the 6-digit code from your authenticator app.', 'danger')
                else:
                    secret = current_user.ensure_two_factor_secret()
                    if verify_totp_code(secret, code):
                        current_user.enable_two_factor()
                        current_user.two_factor_authenticator_app = authenticator_app
                        current_user.two_factor_device_name = device_name
                        db.session.commit()
                        flash('Two-factor authentication updated successfully. Please sign in again.', 'success')
                        logout_user()
                        return redirect('/auth')
                    else:
                        flash('The authentication code was invalid. Please try again.', 'danger')
                return redirect(url_for('users.update_profile', update_2fa='1') + '#two-factor-auth')

            # Update password only
            elif action == 'update_password':
                # require current + new + confirm
                if not form.current_password.data or not form.new_password.data or not form.confirm_password.data:
                    flash('Please provide current and new password (and confirmation).', 'danger')
                elif form.new_password.data != form.confirm_password.data:
                    flash('New passwords do not match.', 'danger')
                else:
                    if current_user.check_password(form.current_password.data):
                        current_user.set_password(form.new_password.data)
                        db.session.commit()
                        flash('Your password has been updated.', 'success')
                        logout_user()
                        return redirect('/auth')
                    else:
                        flash('Current password is incorrect.', 'danger')

            # Fallback: if no explicit action, treat as original (password change)
            else:
                if current_user.check_password(form.current_password.data):
                    current_user.set_password(form.new_password.data)
                    file_field = form.profile_pic.data
                    if file_field and getattr(file_field, 'filename', None):
                        try:
                            orig_name = secure_filename(file_field.filename)
                            if orig_name:
                                prev_pic = current_user.profile_pic
                                ext = orig_name.rsplit('.', 1)[-1].lower()
                                filename = f"user_{current_user.id}_{int(time.time())}.{ext}"
                                folder = current_app.config.get('PROFILE_PIC_FOLDER')
                                os.makedirs(folder, exist_ok=True)
                                dest = os.path.join(folder, filename)
                                file_field.save(dest)
                                rel_path = os.path.join('data', 'profile_pic', filename).replace('\\', '/')
                                current_user.profile_pic = rel_path
                                # remove previous file if different
                                try:
                                    if prev_pic:
                                        prev_basename = prev_pic.split('/')[-1]
                                        if prev_basename and prev_basename != filename:
                                            prev_path = os.path.join(folder, prev_basename)
                                            if os.path.exists(prev_path):
                                                os.remove(prev_path)
                                except Exception:
                                    pass
                        except Exception:
                            flash('Could not save profile picture; please try again.', 'warning')
                    db.session.commit()
                    flash('Your password has been updated.', 'success')
                    logout_user()
                    return redirect('/auth')
                else:
                    flash('Current password is incorrect.', 'danger')
        settings = get_org_settings()
        qr_image_base64 = None
        update_2fa = request.args.get('update_2fa') == '1'
        if current_user.is_authenticated and (not current_user.two_factor_enabled or update_2fa):
            secret = current_user.ensure_two_factor_secret()
            if update_2fa:
                if 'two_factor_update_old_secret' not in session:
                    session['two_factor_update_old_secret'] = current_user.two_factor_secret
                    session['two_factor_update_old_enabled'] = current_user.two_factor_enabled
                    current_user.two_factor_secret = generate_totp_secret()
                    current_user.two_factor_enabled = True
                    secret = current_user.two_factor_secret
            db.session.commit()  # Persist the secret immediately
            qr_uri = build_otpauth_uri(current_user.email, secret, 'ABA Services')
            qr_image_base64 = generate_qr_code_base64(qr_uri)
        return render_template(
            'update_profile.html',
            form=form,
            profile_form=profile_form,
            org_name=settings['org_name'],
            two_factor_secret=current_user.two_factor_secret,
            two_factor_enabled=current_user.two_factor_enabled,
            two_factor_qr_image=qr_image_base64,
            updating_two_factor=update_2fa,
        )
    else:
        abort(403)