// No inline scripts (CSP). Three behaviours, driven by data attributes.
(function () {
  // 1. contest clock: time to start / time left
  document.querySelectorAll(".clock").forEach(function (el) {
    var start = +el.dataset.start, end = +el.dataset.end, skew = Date.now() / 1000 - +el.dataset.now;
    function fmt(s) { s = Math.max(0, Math.floor(s)); var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
      return h + ":" + String(m).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); }
    function tick() { var t = Date.now() / 1000 - skew;
      el.textContent = t < start ? "Bắt đầu sau " + fmt(start - t) : t < end ? "Còn lại " + fmt(end - t) : "Đã kết thúc"; }
    tick(); setInterval(tick, 1000);
  });
  // 2. live scoreboard: the server pushes an event when results may have changed, then we fetch the table
  var board = document.getElementById("board");
  if (board && window.EventSource) {
    var es = new EventSource(board.dataset.stream), first = true;
    es.addEventListener("update", function () {
      if (first) { first = false; return; }          // the first event describes the page we already have
      fetch(board.dataset.fragment, {credentials: "same-origin"}).then(function (r) { return r.text(); })
        .then(function (html) { board.innerHTML = html; });
    });
  }
  // 3. pages with pending results reload themselves
  var r = document.querySelector("[data-refresh]");
  if (r) setTimeout(function () { location.reload(); }, 1000 * +r.dataset.refresh);
})();
