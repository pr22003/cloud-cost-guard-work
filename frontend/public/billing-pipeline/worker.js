/* global loadPyodide */
// This worker runs the existing Python producers. Uploaded values enter Python
// through a JSON string, never as code. All fetched assets are same-origin code.
self.onmessage = async ({ data }) => {
  const progress = (message) => self.postMessage({ type: 'progress', message });
  try {
    progress('Preparing the analysis tools on your device…');
    importScripts('./runtime/pyodide.js');
    const python = await loadPyodide({ indexURL: new URL('./runtime/', self.location.href).href });
    await python.loadPackage('jsonschema');
    const [sources, provenance, business, businessProvenance] = await Promise.all(
  [
    'sources.json',
    'provenance.json',
    'business-intelligence.json',
    'business-intelligence-provenance.json',
  ].map(async name => {
    const response = await fetch(new URL(name, self.location.href));
    if (!response.ok) {
      throw new Error('The analysis tools could not be loaded. Please try again.');
    }
    return response.json();
  })
);
    for (const [name, content] of Object.entries(sources.files)) {
      const destination = '/guard_pipeline/'+name;
      python.FS.mkdirTree(destination.slice(0, destination.lastIndexOf('/')));
      python.FS.writeFile(destination, content, { encoding: 'utf8' });
    }
    for (const [name, item] of Object.entries(business.files)) {
      const bytes = new TextEncoder().encode(item.content);
      const digest = [...new Uint8Array(
        await crypto.subtle.digest('SHA-256', bytes)
      )].map(byte => byte.toString(16).padStart(2, '0')).join('');

      if (digest !== item.sha256) {
        throw new Error('Business intelligence source integrity check failed.');
      }

      const destination = '/guard_pipeline/' + name;
      python.FS.mkdirTree(destination.slice(0, destination.lastIndexOf('/')));
      python.FS.writeFile(destination, item.content, { encoding: 'utf8' });
    }
    progress('Reviewing your bill with FinOps Lite and Watchdog…');
    python.globals.set('guard_payload', JSON.stringify(data));
      const result = python.runPython(`
import sys
sys.path.insert(0, '/guard_pipeline')

from finops_lite.ccac_json import loads_exact, dumps_exact
from tech_spend_command_center.billing import run_billing_pipeline
from business_intelligence.efficiency import analyze_validated_business_efficiency

try:
    payload = loads_exact(guard_payload)
    activity_rows = payload.pop('activityRows', None)

    bundle = run_billing_pipeline(payload)

    if activity_rows is not None:
        try:
            finops_result = loads_exact(bundle['files']['finops-lite.json'])
            bundle['business_efficiency'] = analyze_validated_business_efficiency(
                finops_result, activity_rows
            )
        except (ValueError, KeyError, TypeError) as error:
            bundle['business_efficiency_error'] = str(error)

    guard_result = dumps_exact(bundle)

except (ValueError, KeyError, TypeError) as error:
    guard_result = dumps_exact({'error': str(error)})

finally:
    del guard_payload

guard_result
`);
    const bundle = JSON.parse(result);
    if (bundle.error) { self.postMessage({type: 'error', message: bundle.error}); return; }
    bundle.source_provenance = provenance;
    self.postMessage({type: 'result', bundle});
  } catch (error) {
    // Runtime diagnostics can include source data. Keep unexpected errors local
    // and return only this plain retry instruction to the page.
    self.postMessage({type: 'error', message: 'The local analysis could not finish. Please try again, or use a smaller export. Your bill was not sent anywhere.'});
  }
};
