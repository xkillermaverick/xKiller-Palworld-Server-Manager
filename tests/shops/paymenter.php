<?php
/** Stands in for Paymenter: just enough of it to call our extension the way its ExtensionHelper does. */

namespace App\Attributes {
    #[\Attribute]
    class ExtensionMeta
    {
        public function __construct(public string $name, public string $description, public string $version, public string $author, public string $url = '', public string $icon = '')
        {
        }
    }
}

namespace App\Models {
    class Service
    {
        public int $id = 12;
        public object $user;
    }
}

namespace App\Classes\Extension {
    class Server
    {
        public function __construct(protected array $config)
        {
        }

        public function config($key)
        {
            return $this->config[$key] ?? null;
        }
    }
}

namespace {
    [, $strShop, $strUrl, $strKey, $strDo, $strPlan] = $argv;
    spl_autoload_register(fn ($strClass) => require $strShop . '/extensions/Servers/Palworld/' . basename(str_replace('\\', '/', $strClass)) . '.php');
    $objShop = new Paymenter\Extensions\Servers\Palworld\Palworld(['host' => $strUrl, 'key' => $strKey]);
    (new ReflectionClass($objShop))->getAttributes()[0]->newInstance();
    $objService = new App\Models\Service();
    $objService->user = (object) ['name' => 'Ana Müller', 'email' => 'ana@example.com'];
    $dicSettings = array_column($objShop->getProductConfig(), 'default', 'name');
    $lstWith = [$objService, $dicSettings, json_decode($strPlan, true)];
    try {
        $varSaid = match ($strDo) {
            'test' => $objShop->testConfig(),
            'create' => $objShop->createServer(...$lstWith),
            'pause' => $objShop->suspendServer(...$lstWith),
            'resume' => $objShop->unsuspendServer(...$lstWith),
            'change' => $objShop->upgradeServer(...$lstWith),
            'remove' => $objShop->terminateServer(...$lstWith),
            'open' => $objShop->{$objShop->getActions(...$lstWith)[0]['function']}(...$lstWith),
        };
        echo json_encode(is_string($varSaid) && $strDo === 'test' ? ['problem' => $varSaid] : ['said' => $varSaid]);
    } catch (Throwable $excError) {
        echo json_encode(['problem' => $excError->getMessage()]);
    }
}
