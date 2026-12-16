document.addEventListener("DOMContentLoaded", () => {
  // Auto-dismiss non-critical alerts smoothly after 6 seconds
  const alerts = document.querySelectorAll(".alert.auto-dismiss");
  alerts.forEach((alertEl) => {
    setTimeout(() => {
      if (window.bootstrap && bootstrap.Alert) {
        const bsAlert = bootstrap.Alert.getOrCreateInstance(alertEl);
        bsAlert.close();
      }
    }, 6000);
  });

  // Live quiz progress indicator
  const quizForm = document.getElementById("heritageQuizForm");
  const progressText = document.getElementById("quizProgressText");
  const progressBar = document.getElementById("quizProgressBar");

  if (quizForm && progressText && progressBar) {
    const updateQuizProgress = () => {
      const totalQuestions = 10;
      let answered = 0;
      for (let i = 1; i <= totalQuestions; i++) {
        if (quizForm.querySelector(`input[name="q${i}"]:checked`)) {
          answered += 1;
        }
      }
      const pct = Math.round((answered / totalQuestions) * 100);
      progressText.textContent = `${answered} of ${totalQuestions} answered`;
      progressBar.style.width = `${pct}%`;
      progressBar.setAttribute("aria-valuenow", String(pct));
    };

    quizForm.addEventListener("change", updateQuizProgress);
    updateQuizProgress();
  }

  // Client-side password confirmation validation on registration form
  const registerForm = document.getElementById("registerForm");
  if (registerForm) {
    registerForm.addEventListener("submit", (event) => {
      const pw = document.getElementById("regPassword");
      const confirmPw = document.getElementById("regConfirmPassword");
      if (pw && confirmPw && pw.value !== confirmPw.value) {
        event.preventDefault();
        confirmPw.setCustomValidity("Passwords do not match.");
        confirmPw.reportValidity();
      } else if (confirmPw) {
        confirmPw.setCustomValidity("");
      }
    });
  }
});
