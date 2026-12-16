(() => {
  const landing = document.getElementById("landing");
  if (!landing) return;

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const gsapReady = window.gsap && !reducedMotion;

  const HERO = ".hero-eyebrow, .hero h1, .hero-text > p, .hero-cta, .hero-proof";
  const REVEAL = "#landing .problem-copy, #landing .community-visual, #landing .section-intro, #landing .step, #landing .role-card";

  // Plays the opening animation and the "appear while scrolling" effect.
  // It runs when the home page is really on screen (also again after Logout / Back to home),
  // because animations set up while the page was hidden would otherwise finish unseen.
  function play() {
    if (!gsapReady || landing.hidden) return;
    if (window.ScrollTrigger) {
      gsap.registerPlugin(ScrollTrigger);
      ScrollTrigger.getAll().forEach((t) => t.kill());
    }
    const all = [HERO, ".stage-card-main", ".stage-float", REVEAL];
    gsap.killTweensOf(all);
    gsap.set(all, { clearProps: "opacity,transform,visibility" });

    gsap.from(HERO, { opacity: 0, y: 24, duration: 0.8, stagger: 0.11, ease: "power3.out", delay: 0.12 });
    gsap.from(".stage-card-main", { opacity: 0, y: 28, rotateY: -18, duration: 1.1, ease: "power3.out", delay: 0.25 });
    gsap.from(".stage-float", { opacity: 0, scale: 0.88, duration: 0.7, stagger: 0.16, ease: "back.out(1.6)", delay: 0.7 });

    if (window.ScrollTrigger) {
      gsap.utils.toArray(REVEAL).forEach((element) => {
        gsap.from(element, {
          opacity: 0,
          y: 28,
          duration: 0.72,
          ease: "power2.out",
          scrollTrigger: { trigger: element, start: "top 88%", once: true },
        });
      });
      ScrollTrigger.refresh();
    }
  }

  play();
  window.addEventListener("load", () => { if (window.ScrollTrigger && !landing.hidden) ScrollTrigger.refresh(); });
  new MutationObserver(() => { if (!landing.hidden) requestAnimationFrame(play); })
    .observe(landing, { attributes: true, attributeFilter: ["hidden"] });

  const stage = landing.querySelector(".hero-stage");
  const stageCard = landing.querySelector(".stage-card-main");
  if (stage && !reducedMotion && window.matchMedia("(pointer: fine)").matches) {
    stage.addEventListener("pointermove", (event) => {
      const bounds = stage.getBoundingClientRect();
      const x = (event.clientX - bounds.left) / bounds.width - 0.5;
      const y = (event.clientY - bounds.top) / bounds.height - 0.5;
      if (window.gsap && stageCard) {
        gsap.to(stageCard, { rotateY: -10 + x * 7, rotateX: 4 - y * 6, duration: 0.45, ease: "power2.out", overwrite: true });
      }
    });
    stage.addEventListener("pointerleave", () => {
      if (window.gsap && stageCard) gsap.to(stageCard, { rotateY: -10, rotateX: 4, duration: 0.7, ease: "power2.out", overwrite: true });
    });
  }
})();