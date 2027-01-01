<?php
/**
 * Paymenter extension for xKiller Outpost.
 *
 * A paid order becomes a customer on the control panel, an unpaid one is paused, and an ended one is removed. All of the
 * work happens in the manager. How to set it up: docs/shop.md
 */

namespace Paymenter\Extensions\Servers\Palworld;

use App\Attributes\ExtensionMeta;
use App\Classes\Extension\Server;
use App\Models\Service;
use Throwable;

#[ExtensionMeta(
    name: 'Palworld (xKiller)',
    description: 'Rent out Palworld servers that xKiller Outpost looks after',
    version: '1.0.0',
    author: 'xKiller Clan',
    url: 'https://xkillerclan.com',
)]
class Palworld extends Server
{
    /** Where the manager is, and the key from the page Customers. */
    public function getConfig($values = []): array
    {
        return [
            ['name' => 'host', 'type' => 'text', 'label' => 'Address of the control panel', 'validation' => 'url:http,https', 'required' => true, 'placeholder' => 'https://panel.example.com'],
            ['name' => 'key', 'type' => 'password', 'label' => 'Key', 'required' => true, 'encrypted' => true],
        ];
    }

    /** The plan of a product. */
    public function getProductConfig($values = []): array
    {
        $lstFields = [];
        foreach (PalworldManager::PLAN as $strName => [$strTitle, $strHelp, $intUsual]) {
            $lstFields[] = ['name' => $strName, 'type' => 'number', 'label' => $strTitle, 'description' => $strHelp, 'default' => $intUsual, 'required' => true];
        }
        return $lstFields;
    }

    /** The button that tries the connection. True, or what is wrong. */
    public function testConfig(): bool|string
    {
        try {
            $this->manager()->ask(['do' => 'test']);
            return true;
        } catch (Throwable $excError) {
            return $excError->getMessage();
        }
    }

    /** Paid: makes the customer. */
    public function createServer(Service $service, $settings, $properties): array
    {
        return $this->about($service, ['do' => 'create', 'name' => (string) $service->user->name, 'email' => (string) $service->user->email] + $this->plan($settings, $properties));
    }

    /** Not paid: pauses the servers. The worlds stay. */
    public function suspendServer(Service $service, $settings, $properties): array
    {
        return $this->about($service, ['do' => 'pause', 'why' => '']);
    }

    /** Paid again. */
    public function unsuspendServer(Service $service, $settings, $properties): array
    {
        return $this->about($service, ['do' => 'resume']);
    }

    /** Ended: removes the customer. The worlds stay until somebody deletes them. */
    public function terminateServer(Service $service, $settings, $properties): array
    {
        return $this->about($service, ['do' => 'remove']);
    }

    /** Another product. */
    public function upgradeServer(Service $service, $settings, $properties): array
    {
        return $this->about($service, ['do' => 'change'] + $this->plan($settings, $properties));
    }

    /** The button on the page of the service. */
    public function getActions(Service $service, $settings = [], $properties = []): array
    {
        return [['type' => 'button', 'label' => 'Open control panel', 'function' => 'getControlPanelUrl']];
    }

    /** To the invitation the first time, and to the sign-in page after that. */
    public function getControlPanelUrl(Service $service, $settings = [], $properties = []): string
    {
        return $this->about($service, ['do' => 'open'])['link'];
    }

    /** What the owner set for one customer wins over the product. */
    private function plan(array $settings, array $properties): array
    {
        return PalworldManager::plan(array_merge($settings, $properties));
    }

    /** The manager of this extension. */
    private function manager(): PalworldManager
    {
        return new PalworldManager((string) $this->config('host'), (string) $this->config('key'));
    }

    /** One message about an order. The word in front of its number keeps it apart from the orders of another shop. */
    private function about(Service $service, array $dicWhat): array
    {
        return $this->manager()->ask($dicWhat + ['order' => 'paymenter-' . $service->id]);
    }
}
