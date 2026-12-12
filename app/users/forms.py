from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField, SelectField, PasswordField
from wtforms.validators import DataRequired, Email, EqualTo, Length
from flask_wtf.file import FileField, FileAllowed
from app.utils.validators import validate_phone_number


class SetRoleForm(FlaskForm):
    user_type = SelectField('Role', validators=[DataRequired()], 
                          choices=[("admin", "Admin"), ("supervisor", "Supervisor"), 
                                 ("therapist", "Therapist")],
                          default="therapist")
    submit = SubmitField('Update Role')


class UpdatePasswordForm(FlaskForm):
    # Make password fields optional at form-level; validate in the view only when
    # the user chooses to update the password. This allows the same form to be
    # used to update only the profile picture.
    current_password = PasswordField('Current Password')
    new_password = PasswordField('New Password')
    confirm_password = PasswordField('Confirm New Password')
    profile_pic = FileField('Profile Picture', validators=[FileAllowed(['jpg','jpeg','png','gif','webp'], 'Images only')])
    submit = SubmitField('Update')


class UpdateProfileInformationForm(FlaskForm):
    cell = StringField('Phone Number', validators=[DataRequired(), validate_phone_number])
    address1 = StringField('Address 1', validators=[Length(max=120)])
    address2 = StringField('Address 2', validators=[Length(max=120)])
    city = StringField('City', validators=[Length(max=51)])
    state = SelectField('Province / Territory')
    zipcode = StringField('Postal Code', validators=[Length(max=6)])