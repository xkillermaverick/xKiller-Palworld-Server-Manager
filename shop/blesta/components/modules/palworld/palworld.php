<?php
/**
 * Blesta module for xKiller Outpost.
 *
 * A paid order becomes a customer on the control panel, an unpaid one is paused, and an ended one is removed. All of the
 * work happens in the manager. How to set it up: docs/shop.md
 */

require_once __DIR__ . '/palworld_manager.php';

class Palworld extends Module
{
    /** Loads the words, and what Blesta has to know about this module. */
    public function __construct()
    {
        Loader::loadComponents($this, ['Input']);
        Language::loadLang('palworld', null, __DIR__ . DS . 'language' . DS);
        $this->loadConfig(__DIR__ . DS . 'config.json');
    }

    /* Managers, which Blesta calls module rows */

    /** The page with every manager. */
    public function manageModule($module, array &$vars)
    {
        return $this->page('manage', ['module' => $module]);
    }

    /** The page for a new manager. */
    public function manageAddRow(array &$vars)
    {
        return $this->page('row', ['vars' => (object) $vars, 'title' => Language::_('Palworld.row.add', true)]);
    }

    /** The page that changes one. */
    public function manageEditRow($module_row, array &$vars)
    {
        $objValues = empty($vars) ? $module_row->meta : (object) $vars;
        return $this->page('row', ['vars' => $objValues, 'title' => Language::_('Palworld.row.edit', true)]);
    }

    /** Keeps a manager, after it answered. */
    public function addModuleRow(array &$vars)
    {
        try {
            (new PalworldManager((string) ($vars['host'] ?? ''), (string) ($vars['key'] ?? '')))->ask(['do' => 'test']);
        } catch (Throwable $excError) {
            $this->Input->setErrors(['host' => ['answer' => $excError->getMessage()]]);
            return null;
        }
        return self::meta(['name' => trim((string) ($vars['name'] ?? '')) ?: 'Palworld', 'host' => trim($vars['host']), 'key' => trim($vars['key'])], ['key']);
    }

    /** The same for one that is there already. An empty key means the old one, which the page never shows. */
    public function editModuleRow($module_row, array &$vars)
    {
        $vars['key'] = trim((string) ($vars['key'] ?? '')) ?: ($module_row->meta->key ?? '');
        return $this->addModuleRow($vars);
    }

    /** In a group of managers, the first one is used. */
    public function getGroupOrderOptions()
    {
        return ['first' => Language::_('Palworld.order.first', true)];
    }

    /** The manager for a new order of a group. */
    public function selectModuleRow($module_group_id)
    {
        Loader::loadModels($this, ['ModuleManager']);
        $objGroup = $this->ModuleManager->getGroup($module_group_id);
        return $objGroup && !empty($objGroup->rows) ? $objGroup->rows[0]->id : 0;
    }

    /* Packages */

    /** The plan of a package. */
    public function getPackageFields($vars = null)
    {
        $objFields = new ModuleFields();
        foreach (PalworldManager::PLAN as $strName => [$strTitle, $strHelp, $intUsual]) {
            $objLabel = $objFields->label("$strTitle. $strHelp", "palworld_$strName");
            $objLabel->attach($objFields->fieldText("meta[$strName]", $vars->meta[$strName] ?? $intUsual, ['id' => "palworld_$strName"]));
            $objFields->setField($objLabel);
        }
        return $objFields;
    }

    /** Keeps the plan. */
    public function addPackage(?array $vars = null)
    {
        return self::meta(PalworldManager::plan($vars['meta'] ?? []));
    }

    /** The same for one that is there already. */
    public function editPackage($package, ?array $vars = null)
    {
        return $this->addPackage($vars);
    }

    /* Services */

    /** Nothing is asked from the buyer. */
    public function validateService($package, ?array $vars = null)
    {
        return true;
    }

    /** Paid: makes the customer. Blesta has no number for the service yet, so it gets one of its own. */
    public function addService($package, ?array $vars = null, $parent_package = null, $parent_service = null, $status = 'pending')
    {
        $strOrder = (string) ($vars['order'] ?? '') ?: 'blesta-' . bin2hex(random_bytes(8));
        Loader::loadModels($this, ['Clients']);
        $objClient = $this->Clients->get($vars['client_id'] ?? 0);
        $strName = $objClient ? trim("$objClient->first_name $objClient->last_name") : 'Palworld';
        if (($vars['use_module'] ?? '') === 'true') {
            $dicWhat = ['do' => 'create', 'name' => $strName, 'email' => $objClient ? (string) $objClient->email : ''];
            if (!$this->about($strOrder, $dicWhat + PalworldManager::plan((array) $package->meta))) {
                return null;
            }
        }
        return self::meta(['name' => $strName, 'order' => $strOrder]);
    }

    /** There is nothing to change about a service itself, only its package. */
    public function editService($package, $service, ?array $vars = null, $parent_package = null, $parent_service = null)
    {
        return null;
    }

    /** Another package. */
    public function changeServicePackage($package_from, $package_to, $service, $parent_package = null, $parent_service = null)
    {
        $this->about($this->order($service), ['do' => 'change'] + PalworldManager::plan((array) $package_to->meta));
        return null;
    }

    /** Not paid: pauses the servers. The worlds stay. */
    public function suspendService($package, $service, $parent_package = null, $parent_service = null)
    {
        $this->about($this->order($service), ['do' => 'pause', 'why' => '']);
        return null;
    }

    /** Paid again. */
    public function unsuspendService($package, $service, $parent_package = null, $parent_service = null)
    {
        $this->about($this->order($service), ['do' => 'resume']);
        return null;
    }

    /** Ended: removes the customer. The worlds stay until somebody deletes them. */
    public function cancelService($package, $service, $parent_package = null, $parent_service = null)
    {
        $this->about($this->order($service), ['do' => 'remove']);
        return null;
    }

    /** The tab on the page of a service. */
    public function getClientTabs($package)
    {
        return ['tabOpen' => Language::_('Palworld.open', true)];
    }

    /** Leads to the invitation the first time, and to the sign-in page after that. */
    public function tabOpen($package, $service, ?array $get = null, ?array $post = null, ?array $files = null)
    {
        $dicSaid = $this->about($this->order($service), ['do' => 'open']);
        if (!$dicSaid) {
            return '<p>' . Language::_('Palworld.silent', true) . '</p>';
        }
        $strLink = htmlspecialchars($dicSaid['link'], ENT_QUOTES);
        return "<p><a class=\"btn btn-primary\" href=\"$strLink\" target=\"_blank\" rel=\"noopener\">" . Language::_('Palworld.open', true) . '</a></p>';
    }

    /* Helpers */

    /** The number of the order of a service. */
    private function order($service): string
    {
        return (string) ($this->serviceFieldsToObject($service->fields)->order ?? '');
    }

    /** One message about an order. Blesta hears of a problem through its own list, and then nothing comes back. */
    private function about(string $strOrder, array $dicWhat): ?array
    {
        $objRow = $this->getModuleRow();
        try {
            return (new PalworldManager((string) ($objRow->meta->host ?? ''), (string) ($objRow->meta->key ?? '')))->ask($dicWhat + ['order' => $strOrder]);
        } catch (Throwable $excError) {
            $this->Input->setErrors(['palworld' => ['answer' => $excError->getMessage()]]);
            return null;
        }
    }

    /** Values the way Blesta keeps them. */
    private static function meta(array $dicValues, array $lstSecret = []): array
    {
        $lstMeta = [];
        foreach ($dicValues as $strName => $varValue) {
            $lstMeta[] = ['key' => $strName, 'value' => $varValue, 'encrypted' => in_array($strName, $lstSecret, true) ? 1 : 0];
        }
        return $lstMeta;
    }

    /** A page for the administrator. */
    private function page(string $strName, array $dicWith): string
    {
        $this->view = new View($strName, 'default');
        $this->view->base_uri = $this->base_uri;
        $this->view->setDefaultView('components' . DS . 'modules' . DS . 'palworld' . DS);
        Loader::loadHelpers($this, ['Form', 'Html', 'Widget']);
        foreach ($dicWith as $strKey => $varValue) {
            $this->view->set($strKey, $varValue);
        }
        return $this->view->fetch();
    }
}
