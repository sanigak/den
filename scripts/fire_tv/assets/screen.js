// DOC: fire_tv#playback
(function () {
    const slide = document.querySelector("#slide:not(.opening)");
    const meter = document.querySelector("#segments progress");
    const stage = document.getElementById("stage");
    if (!slide || !meter || !stage || getComputedStyle(document.body).display !== "grid") return null;
    for (const control of document.querySelectorAll(".back, .transport")) control.style.display = "none";
    const offset = Math.floor(Date.now() / 30000) % 5 - 2;
    for (const bar of document.querySelectorAll(".mast, footer")) {
        bar.style.paddingLeft = "calc(3.5vw + " + offset * 0.5 + "vw)";
        bar.style.paddingRight = "calc(3.5vw - " + offset * 0.5 + "vw)";
    }
    const fraction = meter.value;
    const scrollRange = Math.max(0, stage.scrollHeight - stage.clientHeight);
    if (scrollRange > 0) {
        stage.scrollTo({top: scrollRange * Math.max(0, Math.min(1, (fraction - 0.20) / 0.58)), behavior: "smooth"});
    }
    const live = document.getElementById("live").getAttribute("aria-pressed") === "true";
    return [live ? "air" : "break", fraction].join("/");
})();
