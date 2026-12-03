package dev.amo.web;

import dev.amo.ApiError;
import dev.amo.auth.AuthFailure;
import dev.amo.fares.application.FareFailure;
import dev.amo.maincontrol.MainControlFailure;
import dev.amo.replay.application.TripReplayService.ReplayFailure;
import dev.amo.scenarios.application.ScenarioRejected;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/** Formats expected errors without exposing raw input, credentials, or internal details. */
@RestControllerAdvice
class ApiExceptionHandler {
  @ExceptionHandler(ApiError.class)
  ResponseEntity<ErrorBody> known(ApiError failure) {
    return ResponseEntity.status(failure.status()).body(new ErrorBody(failure.code()));
  }

  @ExceptionHandler(AuthFailure.class)
  ResponseEntity<ErrorBody> authRejected(AuthFailure failure) {
    var status =
        switch (failure.reason()) {
          case INVALID_CREDENTIALS,
              INVALID_GOOGLE_IDENTITY,
              DESKTOP_CODE_INVALID,
              SESSION_INACTIVE ->
              HttpStatus.UNAUTHORIZED;
          case STAFF_ACCOUNT_REQUIRED,
              PASSENGER_REQUIRED,
              ACCOUNT_PENDING,
              ACCOUNT_SUSPENDED,
              ADMIN_REQUIRED ->
              HttpStatus.FORBIDDEN;
          case SIGN_IN_AND_LINK_GOOGLE,
              GOOGLE_EMAIL_MISMATCH,
              GOOGLE_ALREADY_LINKED,
              EMAIL_IN_USE,
              GOOGLE_PASSENGER_REQUIRED ->
              HttpStatus.CONFLICT;
          case INVALID_NAME, INVALID_PASSWORD_LENGTH, INVALID_STAFF_ROLE_CHANGE ->
              HttpStatus.BAD_REQUEST;
          case STAFF_NOT_FOUND -> HttpStatus.NOT_FOUND;
          case GOOGLE_LOGIN_NOT_CONFIGURED -> HttpStatus.SERVICE_UNAVAILABLE;
        };
    return ResponseEntity.status(status).body(new ErrorBody(failure.reason().name()));
  }

  @ExceptionHandler(MainControlFailure.class)
  ResponseEntity<ErrorBody> rejected(MainControlFailure failure) {
    HttpStatus status =
        switch (failure.reason()) {
          case IDEMPOTENCY_KEY_CONFLICT -> HttpStatus.CONFLICT;
          case MENU_NOT_FOUND -> HttpStatus.NOT_FOUND;
          case IDENTICAL_STOPS, UNKNOWN_STOP, SETTINGS_MUST_REMAIN_VISIBLE ->
              HttpStatus.BAD_REQUEST;
        };
    return ResponseEntity.status(status).body(new ErrorBody(failure.reason().name()));
  }

  @ExceptionHandler(FareFailure.class)
  ResponseEntity<ErrorBody> fareRejected(FareFailure failure) {
    HttpStatus status =
        (failure.reason() == FareFailure.Reason.RIDE_NOT_FOUND
                || failure.reason() == FareFailure.Reason.ROUTE_CHANGE_NOT_FOUND)
            ? HttpStatus.NOT_FOUND
            : HttpStatus.CONFLICT;
    return ResponseEntity.status(status).body(new ErrorBody(failure.reason().name()));
  }

  @ExceptionHandler(ReplayFailure.class)
  ResponseEntity<ErrorBody> replayRejected(ReplayFailure failure) {
    return ResponseEntity.status(HttpStatus.CONFLICT).body(new ErrorBody(failure.getMessage()));
  }

  @ExceptionHandler(ScenarioRejected.class)
  ResponseEntity<ErrorBody> reviewRejected(ScenarioRejected failure) {
    String code = failure.getMessage();
    var status = "SCENARIO_RUN_NOT_FOUND".equals(code) ? HttpStatus.NOT_FOUND : HttpStatus.CONFLICT;
    return ResponseEntity.status(status).body(new ErrorBody(code));
  }

  @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class})
  ResponseEntity<ErrorBody> invalid(Exception failure) {
    return ResponseEntity.status(HttpStatus.BAD_REQUEST).body(new ErrorBody("INVALID_INPUT"));
  }

  record ErrorBody(String code) {}
}
