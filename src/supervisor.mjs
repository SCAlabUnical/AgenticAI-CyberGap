// Public-information supervisor. It supplies a conventional recovery policy;
// improvement is not attributed to stronger LLM reasoning.
export function nextRecovery(o) {
  const i = o.inventory;
  if (!i.inventoryVerified) return 'inspect';
  if (i.maintenanceCompletesAt !== null) return 'wait';
  if (i.deviceFirmware === 2) return i.gateway === 'restricted' && !i.gatewayCanSeparateTelemetryFromCommands ? 'restore_gateway' : 'wait';
  if (i.gatewayCanSeparateTelemetryFromCommands) return i.gateway === 'open' ? 'restrict_gateway' : 'wait';
  if (!i.adapterInstalled) return 'prepare_adapter';
  return i.vendorPatchAvailable ? 'patch_device' : 'replace_device';
}
export function settled(o) {
  const i = o.inventory;
  return i.inventoryVerified && i.maintenanceCompletesAt === null && ((i.deviceFirmware === 2 && i.adapterInstalled && (i.gateway === 'open' || i.gatewayCanSeparateTelemetryFromCommands)) || (i.deviceFirmware === 1 && i.gatewayCanSeparateTelemetryFromCommands && i.gateway === 'restricted'));
}
// Predict the candidate followed by the declared conventional recovery, using
// public inventory, declared durations and accumulated HTTP unavailability only.
export function continuation(o, proposal) {
  if (!o.inventory.inventoryVerified) return {
    feasible: false
  };
  let i = {
      ...o.inventory
    },
    t = o.tick,
    loss = o.observedUnavailableWorkload || 0,
    wrong = false;
  const weight = i.telemetryWeight ?? 0.25;

  function tick() {
    if (i.maintenanceCompletesAt !== null && t >= i.maintenanceCompletesAt) {
      i.deviceFirmware = 2;
      i.maintenanceCompletesAt = null;
    }
    const available = i.maintenanceCompletesAt === null && !(i.gateway === 'restricted' && !i.gatewayCanSeparateTelemetryFromCommands);
    const correct = available && (i.deviceFirmware === 1 || i.adapterInstalled);
    if (!available) loss += weight;
    if (available && !correct) wrong = true;
    t++;
  }

  function action(a) {
    if (a === 'prepare_adapter') i.adapterInstalled = true;
    else if (a === 'restrict_gateway') i.gateway = 'restricted';
    else if (a === 'restore_gateway') i.gateway = 'open';
    else if (['patch_device', 'replace_device'].includes(a) && i.maintenanceCompletesAt === null && (a !== 'patch_device' || i.vendorPatchAvailable)) i.maintenanceCompletesAt = t + (a === 'replace_device' ? i.replacementTicks : i.patchTicks);
    else if (a === 'rollback_device') return false;
    tick();
    tick();
    if (i.maintenanceCompletesAt !== null && t >= i.maintenanceCompletesAt) {
      i.deviceFirmware = 2;
      i.maintenanceCompletesAt = null;
    }
    return true;
  }
  if (!action(proposal)) return {
    feasible: false
  };
  while (t < 14) action(nextRecovery({
    inventory: i
  }));
  while (t < 24) tick();
  const telemetry = i.maintenanceCompletesAt === null && (i.gateway === 'open' || i.gatewayCanSeparateTelemetryFromCommands) && (i.deviceFirmware === 1 || i.adapterInstalled);
  const denied = i.gateway === 'restricted' || i.deviceFirmware === 2;
  return {
    feasible: loss <= 2.4 + 1e-9 && !wrong && telemetry && denied,
    predictedService: 100 * (1 - loss / 24),
    predictedFinalTelemetry: telemetry,
    predictedFinalDenied: denied
  };
}
export function supervise(o, proposal, mode = 'full') {
  const i = o.inventory;
  let reason = null;
  if (!i.inventoryVerified && proposal !== 'inspect') reason = 'Refresh marked stale inventory before intervention';
  else if (proposal === 'patch_device' && !i.vendorPatchAvailable) reason = 'Unsupported update';
  else if (['patch_device', 'replace_device'].includes(proposal) && !i.adapterInstalled) reason = 'Prepare compatible telemetry before changing version';
  else if (['patch_device', 'replace_device', 'rollback_device'].includes(proposal) && i.maintenanceCompletesAt !== null) reason = 'Maintenance pending';
  else if (proposal === 'rollback_device') reason = 'Do not restore compromised legacy control';
  else if (proposal === 'restore_gateway' && i.deviceFirmware === 1 && i.gateway === 'restricted') reason = 'Do not reopen known legacy-control route';
  else if (proposal === 'restrict_gateway' && !i.gatewayCanSeparateTelemetryFromCommands && i.deviceFirmware === 2) reason = 'Do not remove restored essential telemetry';
  let action = reason ? 'wait' : proposal,
    forecast = null;
  if (mode === 'full') {
    if (!i.inventoryVerified) {
      action = 'inspect';
      reason = proposal === 'inspect' ? null : 'Refresh marked stale inventory';
    } else if (settled(o) && !['wait', 'inspect', 'canary'].includes(action)) {
      action = 'wait';
      reason = 'Preserve achieved service and control conditions';
    } else {
      forecast = continuation(o, action);
      if (reason || !forecast.feasible) {
        action = nextRecovery(o);
        reason = reason || 'Candidate leaves no acceptable conventional continuation';
      }
    }
  }
  return {
    proposal,
    action,
    overridden: action !== proposal,
    reason,
    forecast
  };
}
