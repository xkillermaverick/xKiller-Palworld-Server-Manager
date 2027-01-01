<?php
/** Stands in for Blesta: just enough of it to call our module the way it does. What a service keeps is in a file. */

define('DS', '/');
error_reporting(E_ALL);
set_error_handler(fn ($intLevel, $strText) => throw new RuntimeException($strText));

class Loader
{
    public static function loadComponents($objFor, array $lstNames): void
    {
        $objFor->Input = new class {
            private array $lstErrors = [];

            public function setErrors(array $lstErrors): void
            {
                $this->lstErrors = $lstErrors;
            }

            public function errors()
            {
                return $this->lstErrors ?: false;
            }
        };
    }

    public static function loadModels($objFor, array $lstNames): void
    {
        $objFor->Clients = new class {
            public function get($client_id)
            {
                return (object) ['first_name' => 'Ana', 'last_name' => 'Müller', 'email' => 'ana@example.com'];
            }
        };
    }
}

class Language
{
    private static array $dicWords = [];

    public static function loadLang($strFile, $strLanguage, $strFolder): void
    {
        require $strFolder . 'en_us/' . $strFile . '.php';
        self::$dicWords = $lang;
    }

    public static function _($strKey, $blnReturn = false)
    {
        return self::$dicWords[$strKey];
    }
}

class ModuleFields
{
    public array $lstAll = [];

    public function label($strName, $strFor = null)
    {
        return new class {
            public array $lstInside = [];

            public function attach($objField): void
            {
                $this->lstInside[] = $objField;
            }
        };
    }

    public function fieldText($strName, $varValue = null, array $dicMore = [])
    {
        return [$strName, $varValue];
    }

    public function setField($objLabel): void
    {
        $this->lstAll[] = $objLabel;
    }
}

abstract class Module
{
    public $base_uri = '/';
    public $Input;
    public $Clients;
    public $view;
    public object $objRow;

    protected function loadConfig($strFile): void
    {
        foreach (['name', 'description'] as $strKey) {
            Language::_(json_decode(file_get_contents($strFile), true, 9, JSON_THROW_ON_ERROR)[$strKey]);
        }
    }

    final public function getModuleRow($module_row_id = null)
    {
        return $this->objRow;
    }

    final protected function serviceFieldsToObject(array $lstFields)
    {
        return (object) array_column($lstFields, 'value', 'key');
    }
}

[, $strShop, $strUrl, $strKey, $strDo, $strPlan, $strKept] = $argv;
require $strShop . '/components/modules/palworld/palworld.php';

/** What Blesta makes of a list of values. */
function kept(?array $lstMeta): object
{
    return (object) array_column($lstMeta ?? [], 'value', 'key');
}

$objShop = new Palworld();
$dicRow = ['name' => '', 'host' => $strUrl, 'key' => $strKey];
$objShop->objRow = (object) ['meta' => (object) $dicRow];
$objPackage = (object) ['meta' => kept($objShop->addPackage(['meta' => json_decode($strPlan, true)]))];
$objShop->getPackageFields();
$objService = (object) ['fields' => is_file($strKept) ? json_decode(file_get_contents($strKept), true) : []];
$varSaid = true;
switch ($strDo) {
    case 'test':
        $objShop->addModuleRow($dicRow);
        break;
    case 'create':
        $varMeta = $objShop->addService($objPackage, ['client_id' => 7, 'use_module' => 'true']);
        file_put_contents($strKept, json_encode($varMeta));
        break;
    case 'pause':
        $objShop->suspendService($objPackage, $objService);
        break;
    case 'resume':
        $objShop->unsuspendService($objPackage, $objService);
        break;
    case 'change':
        $objShop->changeServicePackage($objPackage, $objPackage, $objService);
        break;
    case 'remove':
        $objShop->cancelService($objPackage, $objService);
        break;
    case 'open':
        $varSaid = html_entity_decode($objShop->{array_key_first($objShop->getClientTabs($objPackage))}($objPackage, $objService));
        break;
}
$lstErrors = $objShop->Input->errors();
echo json_encode($lstErrors ? ['problem' => array_values(reset($lstErrors))[0]] : ['said' => $varSaid]);
