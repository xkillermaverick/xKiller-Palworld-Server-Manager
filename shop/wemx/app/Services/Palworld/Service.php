<?php
/**
 * WemX service for xKiller Outpost.
 *
 * A paid order becomes a customer on the control panel, an unpaid one is paused, and an ended one is removed. All of the
 * work happens in the manager. How to set it up: docs/shop.md
 */

namespace App\Services\Palworld;

use App\Models\Order;
use App\Models\Package;
use App\Services\ServiceInterface;
use Throwable;

class Service implements ServiceInterface
{
    /** Under this name WemX keeps the settings. */
    public static $key = 'palworld';

    public function __construct(public Order $order)
    {
    }

    /** What WemX shows about this service. */
    public static function metaData(): object
    {
        return (object) ['display_name' => 'Palworld (xKiller)', 'author' => 'xKiller Clan', 'version' => '1.0.0', 'wemx_version' => ['dev', '>=1.8.0']];
    }

    /** Where the manager is, and the key from the page Customers. */
    public static function setConfig(): array
    {
        return [
            ['key' => 'palworld::host', 'name' => 'Address', 'description' => 'The control panel, such as https://panel.example.com', 'type' => 'url', 'rules' => ['required', 'url']],
            ['key' => 'encrypted::palworld::key', 'name' => 'Key', 'description' => 'From the page Customers of the control panel', 'type' => 'password', 'rules' => ['required']],
        ];
    }

    /** The plan of a package. */
    public static function setPackageConfig(Package $package): array
    {
        $lstFields = [];
        foreach (PalworldManager::PLAN as $strName => [$strTitle, $strHelp, $intUsual]) {
            $lstFields[] = ['col' => 'col-6', 'key' => $strName, 'name' => $strTitle, 'description' => $strHelp, 'type' => 'number', 'default_value' => $intUsual, 'rules' => ['required', 'integer', 'min:0']];
        }
        return $lstFields;
    }

    /** Nothing is asked at the checkout. */
    public static function setCheckoutConfig(Package $package): array
    {
        return [];
    }

    /** No buttons of our own. WemX draws the one that opens the panel by itself. */
    public static function setServiceButtons(Order $order): array
    {
        return [];
    }

    /** Paid: makes the customer. */
    public function create(array $data = [])
    {
        $objUser = $this->order->user;
        $strName = trim($objUser->first_name . ' ' . $objUser->last_name);
        return $this->about(['do' => 'create', 'name' => $strName, 'email' => (string) $objUser->email] + self::plan($this->order->package));
    }

    /** Another package. */
    public function upgrade(Package $oldPackage, Package $newPackage)
    {
        return $this->about(['do' => 'change'] + self::plan($newPackage));
    }

    /** Not paid: pauses the servers. The worlds stay. */
    public function suspend(array $data = [])
    {
        return $this->about(['do' => 'pause', 'why' => '']);
    }

    /** Paid again. */
    public function unsuspend(array $data = [])
    {
        return $this->about(['do' => 'resume']);
    }

    /** Ended: removes the customer. The worlds stay until somebody deletes them. */
    public function terminate(array $data = [])
    {
        return $this->about(['do' => 'remove']);
    }

    /** To the invitation the first time, and to the sign-in page after that. */
    public function loginToPanel(Order $order)
    {
        try {
            return redirect((new self($order))->about(['do' => 'open'])['link']);
        } catch (Throwable) {
            return redirect()->back()->withError('The control panel does not answer. Try again later.');
        }
    }

    /** The button that tries the connection. */
    public static function testConnection()
    {
        try {
            self::manager()->ask(['do' => 'test']);
        } catch (Throwable $excError) {
            return redirect()->back()->withError(htmlspecialchars($excError->getMessage()));
        }
        return redirect()->back()->withSuccess('It works.');
    }

    /** The plan of a package as numbers. */
    private static function plan(Package $package): array
    {
        $dicFrom = [];
        foreach (PalworldManager::PLAN as $strName => [, , $intUsual]) {
            $dicFrom[$strName] = $package->data($strName, $intUsual);
        }
        return PalworldManager::plan($dicFrom);
    }

    /** The manager of this service. */
    private static function manager(): PalworldManager
    {
        return new PalworldManager((string) settings('palworld::host'), (string) settings('encrypted::palworld::key'));
    }

    /** One message about an order. The word in front of its number keeps it apart from the orders of another shop. */
    private function about(array $dicWhat): array
    {
        return self::manager()->ask($dicWhat + ['order' => 'wemx-' . $this->order->id]);
    }
}
