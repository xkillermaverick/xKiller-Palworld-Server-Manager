<?php
/** Stands in for WemX: just enough of it to call our service the way it does. */

namespace App\Services {
    interface ServiceInterface
    {
    }
}

namespace App\Models {
    class Package
    {
        public function __construct(private array $dicData)
        {
        }

        public function data($key, $default = null)
        {
            return $this->dicData[$key] ?? $default;
        }
    }

    class Order
    {
        public int $id = 12;

        public function __construct(public object $user, public Package $package)
        {
        }
    }
}

namespace {
    [, $strShop, $strUrl, $strKey, $strDo, $strPlan] = $argv;

    /** The settings of WemX. */
    function settings($key)
    {
        return ['palworld::host' => $GLOBALS['strUrl'], 'encrypted::palworld::key' => $GLOBALS['strKey']][$key];
    }

    /** Remembers where somebody is sent, and with which message. */
    function redirect($to = '')
    {
        return new class ($to) {
            public string $strProblem = '';

            public function __construct(public string $strTo)
            {
            }

            public function back()
            {
                return $this;
            }

            public function withError($text)
            {
                $this->strProblem = $text;
                return $this;
            }

            public function withSuccess($text)
            {
                return $this;
            }
        };
    }

    spl_autoload_register(fn ($strClass) => require $strShop . '/app/Services/Palworld/' . basename(str_replace('\\', '/', $strClass)) . '.php');
    $objPackage = new App\Models\Package(json_decode($strPlan, true));
    $objOrder = new App\Models\Order((object) ['first_name' => 'Ana', 'last_name' => 'Müller', 'email' => 'ana@example.com'], $objPackage);
    $objShop = new App\Services\Palworld\Service($objOrder);
    foreach ([$objShop::setConfig(), $objShop::setPackageConfig($objPackage)] as $lstFields) {
        array_map(fn ($dicField) => $dicField['key'] . $dicField['name'] . implode($dicField['rules']), $lstFields);
    }
    try {
        $varSaid = match ($strDo) {
            'test' => $objShop::testConnection(),
            'create' => $objShop->create(),
            'pause' => $objShop->suspend(),
            'resume' => $objShop->unsuspend(),
            'change' => $objShop->upgrade($objPackage, $objPackage),
            'remove' => $objShop->terminate(),
            'open' => $objShop->loginToPanel($objOrder),
        };
        if (is_object($varSaid)) {
            $varSaid = $varSaid->strProblem ? null : ($varSaid->strTo ?: true);
        }
        echo json_encode($varSaid === null ? ['problem' => 'refused'] : ['said' => $varSaid]);
    } catch (Throwable $excError) {
        echo json_encode(['problem' => $excError->getMessage()]);
    }
}
