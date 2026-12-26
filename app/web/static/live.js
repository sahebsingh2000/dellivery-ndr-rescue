// Keeps an ops page live: re-fetches it and swaps the content in, unless the
// person is typing or has a form field focused.
(function () {
  var me = document.currentScript, sel = me.dataset.target || "main", every = +(me.dataset.every || 10000);
  function busy() {
    var a = document.activeElement;
    if (a && /INPUT|TEXTAREA|SELECT/.test(a.tagName)) return true;
    return Array.prototype.some.call(document.querySelectorAll("input[type=text],input:not([type]),textarea"),
      function (x) { return x.value && x.name !== "q"; });
  }
  setInterval(function () {
    if (document.hidden || busy()) return;
    fetch(location.href, { credentials: "same-origin" }).then(function (r) { return r.ok ? r.text() : null; })
      .then(function (html) {
        if (!html) return;
        var doc = new DOMParser().parseFromString(html, "text/html");
        var fresh = doc.querySelector(sel), cur = document.querySelector(sel);
        if (fresh && cur && fresh.innerHTML !== cur.innerHTML) {
          var th = cur.querySelector(".thread"), keep = th && th.scrollHeight - th.scrollTop - th.clientHeight < 40;
          cur.innerHTML = fresh.innerHTML;
          var th2 = cur.querySelector(".thread"); if (th2 && keep) th2.scrollTop = th2.scrollHeight;
        }
      }).catch(function () {});
  }, every);
})();
