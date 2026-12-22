class AppError(Exception):
    """Base class for errors that should be turned into a clean JSON response."""

    status_code: int = 400

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class EmailAlreadyRegisteredError(AppError):
    status_code = 409


class InvalidCredentialsError(AppError):
    status_code = 401


class WrongCurrentPasswordError(AppError):
    # Not 401: the app treats a 401 as an expired session and signs the user out.
    status_code = 400


class UserNotFoundError(AppError):
    status_code = 404


class InvalidOtpError(AppError):
    status_code = 400


class OtpExpiredError(AppError):
    status_code = 400


class TooManyOtpAttemptsError(AppError):
    status_code = 429


class InvalidResetTokenError(AppError):
    status_code = 400


class AccountNotActivatedError(AppError):
    status_code = 403


class InvalidActivationTokenError(AppError):
    status_code = 400
