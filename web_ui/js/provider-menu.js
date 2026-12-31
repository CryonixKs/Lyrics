/* Compact provider selector preview. Backend integration is handled by Python. */
(function () {
  const selector = document.getElementById('providerSelect');
  const status = document.getElementById('providerStatus');
  if (!selector || !status) return;
  selector.addEventListener('change', () => {
    status.textContent = selector.value === 'Auto'
      ? 'Cambio automático activado'
      : 'Preferido: ' + selector.value + ' · habrá respaldo automático';
    window.dispatchEvent(new CustomEvent('lyrics-provider-change', {
      detail: { provider: selector.value }
    }));
  });
})();
