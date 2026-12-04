/* One lifecycle decision used by the browser, estimator and tests. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.LLMAvailability = factory();
})(typeof globalThis === "undefined" ? this : globalThis, function () {
  "use strict";
  var PRECISE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;
  var DATE = /^\d{4}-\d{2}-\d{2}$/;
  function instant(value) {
    if (typeof value !== "string" || !PRECISE.test(value) || !Number.isFinite(Date.parse(value))) return null;
    if (new Date(value.slice(0, 10)).toISOString().slice(0, 10) !== value.slice(0, 10)) return null;
    return Date.parse(value);
  }
  /* Midnight on `date` in UTC+14, the earliest that civil date on earth. */
  function earliestDateInstant(date) {
    if (typeof date !== "string" || !DATE.test(date)) return null;
    var t = Date.parse(date + "T00:00:00+14:00");
    return Number.isFinite(t) ? t : null;
  }
  function availability(model, at) {
    var time = instant(at), life = model && model.lifecycle;
    if (time === null) throw new Error("Availability requires an ISO instant with timezone");
    if (!life) return { status: "active", estimable: true, reason: null };
    var end = instant(life.retired_at);
    if (life.status === "retired" && !life.conflict &&
        (end === null || life.precision !== "instant" || !life.timezone)) {
      var observed = instant(life.observed_at);
      return { status: observed !== null && time < observed ? "history_unknown" : "retired",
        estimable: false, reason: life.note };
    }
    if (life.conflict || life.status === "pending_confirmation")
      return { status: "pending_confirmation", estimable: true, reason: life.note };
    if (life.retired_at && (life.precision !== "instant" || !life.timezone || end === null))
      return { status: "pending_confirmation", estimable: true, reason: life.note };
    /* Date-only official announcement with status scheduled: refuse at the earliest
       occurrence of retirement_date (UTC+14 midnight). Do not invent retired_at. */
    if (life.status === "scheduled" && life.precision === "date" && !life.retired_at) {
      var cutoff = earliestDateInstant(life.retirement_date);
      if (cutoff === null) return { status: "pending_confirmation", estimable: true, reason: life.note };
      if (time >= cutoff) return { status: "retired", estimable: false, reason: life.note };
      return { status: "scheduled", estimable: true, reason: life.note };
    }
    if (end !== null && time >= end)
      return { status: "retired", estimable: false, reason: life.note };
    return { status: end !== null ? "scheduled" : "active", estimable: true, reason: life.note };
  }
  return { availability: availability, instant: instant, earliestDateInstant: earliestDateInstant };
});
