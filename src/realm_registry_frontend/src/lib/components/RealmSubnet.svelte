<script>
  import { _ } from 'svelte-i18n';
  import { canisterSubnet } from '$lib/canister-subnet.js';
  import { getSubnetGeo, regionFlagGroups, subnetGeoTitle, subnetShortLabel } from '$lib/subnet-geo.js';

  /** The realm's backend canister. Nothing shows for a listing without one, or while the read is out. */
  export let canisterId = '';
  /** False where the page prints its own "Subnet" label (the deployment page's meta row). */
  export let showLabel = true;
  /** The subnet once read ('' until then, or when it can't be): bind to it to show a row only when there is one. */
  export let subnetId = '';
  let geo = null;
  let loadedFor = null;

  $: if (canisterId !== loadedFor) load(canisterId);

  async function load(id) {
    loadedFor = id;
    subnetId = '';
    geo = null;
    const subnet = await canisterSubnet(id);
    if (id !== loadedFor) return;
    subnetId = subnet;
    if (!subnet) return;
    try {
      const found = await getSubnetGeo(subnet);
      if (id === loadedFor) geo = found;
    } catch {
      // The countries come from the IC Dashboard API; without them the id still shows.
    }
  }

  $: groups = regionFlagGroups(geo?.orderedCountries || []);
  $: title = [subnetId, subnetGeoTitle(geo)].filter(Boolean).join('\n');
</script>

{#if subnetId}
  <span class="realm-subnet" {title}>
    {#if showLabel}<span class="label">{$_('realm_subnet.label')}</span>{/if}
    <a
      class="id"
      href="https://dashboard.internetcomputer.org/subnet/{subnetId}"
      target="_blank"
      rel="noopener noreferrer"
      on:click|stopPropagation
    >{subnetShortLabel(subnetId)}</a>
    {#if groups.length}
      <span class="flags" role="img" aria-label={geo.countryNames.join(', ')}>
        {#each groups as group, i (group.region)}
          {#if i > 0}<span class="region-gap" aria-hidden="true"></span>{/if}
          {#each group.countries as country (country.code)}
            <span class="flag" title="{group.label}: {country.name}">{country.flag}</span>
          {/each}
        {/each}
      </span>
    {/if}
  </span>
{/if}

<style>
  .realm-subnet {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.375rem;
    font-size: 0.75rem;
    color: var(--text-tertiary, #737373);
    min-width: 0;
  }
  .label {
    font-weight: 500;
  }
  .id {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-weight: 600;
    color: var(--text-primary, #262626);
    text-decoration: none;
  }
  .id:hover {
    text-decoration: underline;
  }
  .flags {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.12rem;
    font-size: 0.9375rem;
    line-height: 1;
  }
  .region-gap {
    width: 0.4rem;
  }
</style>
