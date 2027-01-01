<?php
/**
 * WHMCS module for xKiller Palworld Server Manager.
 *
 * A paid order becomes a customer on the control panel, an unpaid one is paused, and an ended one is removed. All of the
 * work happens in the manager. This file only tells it what WHMCS wants, in messages signed with the key from the
 * Customers page. The key itself is never sent.
 *
 * Copy the folder "modules" into the folder of WHMCS. How to set it up: docs/shop.md
 */

if (!defined('WHMCS')) {
    die('This file cannot be opened directly.');
}

/** Seconds until an answer has to be there. */
const PALWORLD_WAIT = 40;

/** What WHMCS shows about this module. */
function palworld_MetaData(): array
{
    return [
        'DisplayName' => 'Palworld (xKiller)',
        'APIVersion' => '1.1',
        'RequiresServer' => true,
        'DefaultNonSSLPort' => '8450',
        'DefaultSSLPort' => '443',
        'ServiceSingleSignOnLabel' => 'Open control panel',
    ];
}

/** The plan of a product. WHMCS hands these back as configoption1 to configoption7, in this order. */
function palworld_ConfigOptions(): array
{
    return [
        'Servers' => ['Type' => 'text', 'Size' => '5', 'Default' => '1', 'Description' => 'How many servers'],
        'Players' => ['Type' => 'text', 'Size' => '5', 'Default' => '32', 'Description' => 'Most players on each'],
        'People' => ['Type' => 'text', 'Size' => '5', 'Default' => '5', 'Description' => 'How many people they can invite'],
        'Memory' => ['Type' => 'text', 'Size' => '5', 'Default' => '0', 'Description' => 'GB for each server, 0 for no limit'],
        'Cores' => ['Type' => 'text', 'Size' => '5', 'Default' => '0', 'Description' => 'Processor cores for each server, 0 for all'],
        'Disk' => ['Type' => 'text', 'Size' => '5', 'Default' => '0', 'Description' => 'GB for the world and its backups, 0 for no limit'],
        'Backups' => ['Type' => 'text', 'Size' => '5', 'Default' => '0', 'Description' => 'How many are kept, 0 for no limit'],
    ];
}

/** Paid: makes the customer. */
function palworld_CreateAccount(array $dicParams): string
{
    $dicClient = $dicParams['clientsdetails'] ?? [];
    $strName = trim(($dicClient['firstname'] ?? '') . ' ' . ($dicClient['lastname'] ?? ''));
    return palworld_do(__FUNCTION__, $dicParams, ['do' => 'create', 'name' => $strName, 'email' => (string) ($dicClient['email'] ?? '')] + palworld_plan($dicParams));
}

/** Not paid: pauses the servers. The worlds stay. */
function palworld_SuspendAccount(array $dicParams): string
{
    return palworld_do(__FUNCTION__, $dicParams, ['do' => 'pause', 'why' => (string) ($dicParams['suspendreason'] ?? '')]);
}

/** Paid again. */
function palworld_UnsuspendAccount(array $dicParams): string
{
    return palworld_do(__FUNCTION__, $dicParams, ['do' => 'resume']);
}

/** Ended: removes the customer. The worlds stay until somebody deletes them. */
function palworld_TerminateAccount(array $dicParams): string
{
    return palworld_do(__FUNCTION__, $dicParams, ['do' => 'remove']);
}

/** Another product. */
function palworld_ChangePackage(array $dicParams): string
{
    return palworld_do(__FUNCTION__, $dicParams, ['do' => 'change'] + palworld_plan($dicParams));
}

/** The button on the page of the product: to the invitation the first time, and to the sign-in page after that. */
function palworld_ServiceSingleSignOn(array $dicParams): array
{
    try {
        $dicSaid = palworld_ask($dicParams, ['do' => 'open', 'order' => palworld_order($dicParams)]);
        return ['success' => true, 'redirectTo' => $dicSaid['link']];
    } catch (Throwable $excError) {
        palworld_log(__FUNCTION__, $dicParams, $excError->getMessage());
        return ['success' => false, 'errorMsg' => 'The control panel does not answer. Try again later.'];
    }
}

/** The button "Test Connection" in the settings of the server. */
function palworld_TestConnection(array $dicParams): array
{
    try {
        palworld_ask($dicParams, ['do' => 'test']);
        return ['success' => true, 'error' => ''];
    } catch (Throwable $excError) {
        return ['success' => false, 'error' => $excError->getMessage()];
    }
}

/* Helpers */

/** The plan of the product. */
function palworld_plan(array $dicParams): array
{
    return [
        'servers' => (int) ($dicParams['configoption1'] ?: 1),
        'players' => (int) $dicParams['configoption2'],
        'people' => (int) $dicParams['configoption3'],
        'memory' => (int) ($dicParams['configoption4'] ?? 0),
        'cores' => (int) ($dicParams['configoption5'] ?? 0),
        'disk' => (int) ($dicParams['configoption6'] ?? 0),
        'backups' => (int) ($dicParams['configoption7'] ?? 0),
    ];
}

/** The number of the order. The word in front keeps it apart from the orders of another shop. */
function palworld_order(array $dicParams): string
{
    return 'whmcs-' . (int) $dicParams['serviceid'];
}

/** Does one thing and says how it went, the way WHMCS wants to hear it. */
function palworld_do(string $strFunction, array $dicParams, array $dicWhat): string
{
    try {
        palworld_ask($dicParams, $dicWhat + ['order' => palworld_order($dicParams)]);
        return 'success';
    } catch (Throwable $excError) {
        palworld_log($strFunction, $dicParams, $excError->getMessage());
        return $excError->getMessage();
    }
}

/** Sends one signed message and gives the answer. */
function palworld_ask(array $dicParams, array $dicWhat): array
{
    $strKey = trim((string) ($dicParams['serveraccesshash'] ?? '')) ?: trim((string) ($dicParams['serverpassword'] ?? ''));
    $strHost = trim((string) ($dicParams['serverhostname'] ?? '')) ?: trim((string) ($dicParams['serverip'] ?? ''));
    $blnSafe = !empty($dicParams['serversecure']);
    if ($strKey === '' || $strHost === '') {
        throw new RuntimeException('Fill in the hostname and the access hash of the server.');
    }
    if (!$blnSafe && !in_array($strHost, ['localhost', '127.0.0.1'], true)) {
        throw new RuntimeException('Tick Secure for this server. Invitations must not travel in the open.');
    }
    $strPort = trim((string) ($dicParams['serverport'] ?? ''));
    $strUrl = ($blnSafe ? 'https://' : 'http://') . $strHost . ($strPort !== '' ? ":$strPort" : '') . '/shop/order';
    // Every signature works once. Something random keeps two equal messages in one second apart.
    $strBody = json_encode($dicWhat + ['once' => bin2hex(random_bytes(8))], JSON_THROW_ON_ERROR | JSON_INVALID_UTF8_SUBSTITUTE);
    $strTime = (string) time();
    $strSeal = hash_hmac('sha256', "$strTime.$strBody", $strKey);

    $objCall = curl_init($strUrl);
    curl_setopt_array($objCall, [
        CURLOPT_POST => true,
        CURLOPT_POSTFIELDS => $strBody,
        CURLOPT_HTTPHEADER => ['Content-Type: application/json', "X-Palworld-Signature: t=$strTime,v1=$strSeal"],
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 10,
        CURLOPT_TIMEOUT => PALWORLD_WAIT,
        // A key travels nowhere, but an invitation comes back. So the certificate has to be right.
        CURLOPT_SSL_VERIFYPEER => true,
        CURLOPT_SSL_VERIFYHOST => 2,
    ]);
    $varAnswer = curl_exec($objCall);
    $strProblem = curl_error($objCall);
    $intStatus = (int) curl_getinfo($objCall, CURLINFO_RESPONSE_CODE);
    if ($varAnswer === false) {
        throw new RuntimeException("The control panel cannot be reached: $strProblem");
    }
    $dicSaid = json_decode((string) $varAnswer, true);
    if ($intStatus !== 200 || !is_array($dicSaid)) {
        throw new RuntimeException(is_array($dicSaid) && isset($dicSaid['problem']) ? (string) $dicSaid['problem'] : "The control panel answered with $intStatus.");
    }
    return $dicSaid;
}

/** Writes a problem into the module log of WHMCS, without the key. */
function palworld_log(string $strFunction, array $dicParams, string $strProblem): void
{
    $lstSecret = array_filter([$dicParams['serveraccesshash'] ?? '', $dicParams['serverpassword'] ?? '']);
    logModuleCall('palworld', $strFunction, ['order' => $dicParams['serviceid'] ?? ''], $strProblem, '', $lstSecret);
}
