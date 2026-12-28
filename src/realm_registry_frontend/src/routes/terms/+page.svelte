<script>
  import LegalPage from '$lib/components/LegalPage.svelte';
  import { CONFIG } from '$lib/config.js';
  import { isDemoEnvironment } from '$lib/demo-environment.js';
  import { demoTerms } from '$lib/legal/demo.js';
  import { parseLegalText } from '$lib/legal/legal-text.js';
  import source from '$lib/legal/terms.md?raw';

  const own = parseLegalText(source);
</script>

<LegalPage doc="terms" own={isDemoEnvironment(CONFIG.gos_environment) ? demoTerms(own) : own} />
