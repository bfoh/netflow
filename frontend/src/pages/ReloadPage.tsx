import { Anchor, Button, Card, List, Text } from '@mantine/core';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';

import { Notice } from '../components/Notice';
import { PageHeader, QueryState } from '../components/Page';
import { BaseThenSite } from '../features/plans/BaseThenSite';
import { OneFile } from '../features/plans/OneFile';
import { canLoadFiles } from '../features/plans/readiness';
import { ScfByHand } from '../features/plans/ScfByHand';
import { ROLES } from '../features/stage/roles';
import { useSystemCrumbs } from '../features/systems/crumbs';
import { useDevice, useDrivers } from '../hooks/queries';
import { paths } from '../paths';

/**
 * A new configuration on a device that is already staged, e.g. on a live site (D-144). The way
 * follows its model: a FortiGate gets its base file, then its site file (D-070, D-071); a
 * Black Box, a 2930F or the modem one new file; the BBU is loaded by hand in its portal and
 * recorded. A new unit is staged in Stage a system instead; this does not reopen a finished
 * system.
 */
export function ReloadPage() {
  const { deviceId = '' } = useParams();
  const [params] = useSearchParams();
  const version = params.get('version');
  const device = useDevice(deviceId);
  const drivers = useDrivers();
  const navigate = useNavigate();
  const crumbs = useSystemCrumbs(device.data?.project_id);
  const d = device.data;
  if (!d) return <QueryState isLoading={device.isLoading} error={device.error} />;
  const role = ROLES.find((r) => r.model === d.model);
  const byHand = d.capabilities.includes('supports_guided_staging');
  const notes = drivers.data?.find((x) => x.driver_id === d.driver_id)?.reload_notes ?? [];
  return (
    <>
      <PageHeader title={`${byHand ? 'Load a new SCF' : 'Load a new configuration'} · ${d.name}`}
        breadcrumbs={[...crumbs, { label: d.name, to: paths.device(d.id) }]}
        description="For a device that is already staged, for example on a live site. A new unit is staged in Stage a system."
        secondary={<Button variant="default" component={Link} to={paths.device(d.id)}>Device page</Button>} />
      {notes.length > 0 && (
        <Notice kind="settled" live={false} mb="md" title={`Before you load ${d.name}`}>
          <List size="sm" spacing={2}>{notes.map((n) => <List.Item key={n}>{n}</List.Item>)}</List>
        </Notice>
      )}
      <Card withBorder>
        {byHand ? <ScfByHand device={d} />
          : !canLoadFiles(d) ? <Text size="sm">UNDM cannot load a file into its model.</Text>
            : role?.steps.includes('base') && role.steps.includes('site')
              ? <BaseThenSite device={d} initialVersion={version} reopen={false}
                onMade={(id) => void navigate(paths.staging(id))} />
              : <OneFile device={d} initialVersion={version} onMade={(id) => void navigate(paths.plan(id))} />}
      </Card>
      <Text size="xs" c="dimmed" mt="md">The plan is checked and previewed against the device, then needs approval before it runs.
        Its firmware is upgraded on the <Anchor component={Link} to={paths.firmware()} size="xs">Firmware page</Anchor>.</Text>
    </>
  );
}
