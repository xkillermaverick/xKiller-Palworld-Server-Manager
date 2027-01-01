<?php
/*
 * Runs inside a WordPress for the app, in a PHP of its own (core/websites/care.py). It is never put into the website.
 *
 *   {"do": "install", ...}   sets a new WordPress up, so that nobody else can become its owner
 *   {"do": "look"}           says what is newer
 *   {"do": "renew"}          lets WordPress update itself: WordPress, plug-ins, themes and languages
 *
 * Everything is done by WordPress's own functions, which check each download before they use it.
 */
ignore_user_abort( true );
ob_start();
$objAsked = json_decode( (string) file_get_contents( 'php://input' ) );

/* Gives the answer between two marks, because a plug-in may have said something too. */
function xkiller_say( array $arrSaid ) {
	while ( ob_get_level() ) {
		ob_end_clean();
	}
	echo '<<care>>', json_encode( $arrSaid ), '<<care>>';
	exit;
}

/* An error that ends PHP is an answer as well. */
register_shutdown_function(
	function () {
		$arrLast = error_get_last();
		if ( $arrLast && ( $arrLast['type'] & ( E_ERROR | E_PARSE | E_CORE_ERROR | E_COMPILE_ERROR ) ) ) {
			while ( ob_get_level() ) {
				ob_end_clean();
			}
			echo '<<care>>', json_encode( array( 'problem' => strtok( $arrLast['message'], "\n" ) ) ), '<<care>>';
		}
	}
);

if ( ! $objAsked || ! is_file( $objAsked->root . '/wp-load.php' ) ) {
	xkiller_say( array( 'problem' => 'There is no WordPress in this folder.' ) );
}
if ( 'install' === $objAsked->do ) {
	define( 'WP_INSTALLING', true );
	/* The owner is sitting in front of the app, so there is no letter to send. */
	function wp_new_blog_notification() {}
}
require $objAsked->root . '/wp-load.php';

if ( 'install' === $objAsked->do ) {
	require_once ABSPATH . 'wp-admin/includes/upgrade.php';
	if ( is_blog_installed() ) {
		xkiller_say( array( 'problem' => 'This WordPress has an owner already.' ) );
	}
	$arrMade = wp_install( $objAsked->title, $objAsked->user, $objAsked->email, true, '', $objAsked->password, isset( $wp_local_package ) ? $wp_local_package : '' );
	if ( empty( $arrMade['user_id'] ) || is_wp_error( $arrMade['user_id'] ) ) {
		xkiller_say( array( 'problem' => 'WordPress could not make the account.' ) );
	}
	/* Addresses that can be read, the clock of this computer, and no door that only senders of spam use. */
	$wp_rewrite->set_permalink_structure( '/%postname%/' );
	$wp_rewrite->flush_rules( false );
	if ( in_array( $objAsked->zone, timezone_identifiers_list(), true ) ) {
		update_option( 'timezone_string', $objAsked->zone );
	}
	update_option( 'default_pingback_flag', 0 );
	update_option( 'default_ping_status', 'closed' );
	xkiller_say( array( 'done' => true ) );
}

require_once ABSPATH . 'wp-admin/includes/admin.php';
require_once ABSPATH . 'wp-admin/includes/class-wp-upgrader.php';
$blnSmall = ! empty( $objAsked->small );
$arrSkip  = isset( $objAsked->skip ) ? (array) $objAsked->skip : array();
$arrOnly  = isset( $objAsked->only ) ? (array) $objAsked->only : array();

/* What an update is called here: its kind and its name in WordPress. */
function xkiller_mark( $strKind, $objItem ) {
	return 'core' === $strKind ? 'core' : $strKind . ':' . ( 'plugin' === $strKind ? $objItem->plugin : $objItem->theme );
}

/* Says if something may be updated now: not when exactly that version broke the website before. */
function xkiller_wants( $strKind ) {
	return function ( $blnYes, $objItem ) use ( $strKind ) {
		global $arrSkip, $arrOnly;
		$strMark = xkiller_mark( $strKind, $objItem );
		$strNew  = 'core' === $strKind ? $objItem->current : $objItem->new_version;
		if ( isset( $arrSkip[ $strMark ] ) && $arrSkip[ $strMark ] === $strNew ) {
			return false;
		}
		return ( ! $arrOnly || in_array( $strMark, $arrOnly, true ) ) && ( 'core' !== $strKind || $blnYes );
	};
}
add_filter( 'automatic_updater_disabled', '__return_false', 99 );
add_filter( 'allow_dev_auto_core_updates', '__return_false', 99 );
add_filter( 'allow_minor_auto_core_updates', '__return_true', 99 );
add_filter( 'allow_major_auto_core_updates', $blnSmall ? '__return_false' : '__return_true', 99 );
foreach ( array( 'core', 'plugin', 'theme' ) as $strKind ) {
	add_filter( 'auto_update_' . $strKind, xkiller_wants( $strKind ), 99, 2 );
}
add_filter( 'auto_update_translation', '__return_true', 99 );
/* The app tells what happened. Nobody needs the same in a letter. */
foreach ( array( 'auto_core_update_send_email', 'auto_plugin_update_send_email', 'auto_theme_update_send_email', 'automatic_updates_send_debug_email' ) as $strLetter ) {
	add_filter( $strLetter, '__return_false', 99 );
}

wp_version_check( array(), true );
wp_update_plugins();
wp_update_themes();

/* Everything that would be updated now, by its mark. */
function xkiller_newer() {
	$arrFound = array();
	$objCore  = find_core_auto_update();
	if ( $objCore && apply_filters( 'auto_update_core', Core_Upgrader::should_update_to_version( $objCore->current ), $objCore ) ) {
		$arrFound['core'] = array( 'name' => 'WordPress', 'version' => $objCore->current );
	}
	foreach ( array( 'plugin' => 'update_plugins', 'theme' => 'update_themes' ) as $strKind => $strWhere ) {
		$objAll = get_site_transient( $strWhere );
		foreach ( $objAll && ! empty( $objAll->response ) ? $objAll->response : array() as $strName => $mixItem ) {
			$objItem = (object) $mixItem;
			/* One that is bought has no download here. Its maker updates it. */
			if ( empty( $objItem->package ) || ! apply_filters( 'auto_update_' . $strKind, true, $objItem ) ) {
				continue;
			}
			$strShown = $strName;
			if ( 'plugin' === $strKind && is_file( WP_PLUGIN_DIR . '/' . $strName ) ) {
				$arrAbout = get_plugin_data( WP_PLUGIN_DIR . '/' . $strName, false, false );
				$strShown = $arrAbout['Name'];
			} elseif ( 'theme' === $strKind ) {
				$strShown = wp_get_theme( $strName )->get( 'Name' );
			}
			$arrFound[ xkiller_mark( $strKind, $objItem ) ] = array( 'name' => $strShown, 'version' => $objItem->new_version );
		}
	}
	return $arrFound;
}

/* The version in the files, because the one in the memory is from before the update. */
function xkiller_version() {
	include ABSPATH . WPINC . '/version.php';
	return $wp_version;
}

$arrBefore = xkiller_newer();
if ( 'renew' !== $objAsked->do ) {
	xkiller_say( array( 'newer' => $arrBefore, 'version' => xkiller_version() ) );
}
if ( ! wp_is_file_mod_allowed( 'automatic_updater' ) ) {
	xkiller_say( array( 'problem' => 'This website forbids updates (DISALLOW_FILE_MODS in wp-config.php).' ) );
}
$arrResults = array();
add_action(
	'automatic_updates_complete',
	function ( $arrAll ) use ( &$arrResults ) {
		$arrResults = $arrAll;
	}
);
$objUpdater = new WP_Automatic_Updater();
if ( $objUpdater->is_disabled() ) {
	xkiller_say( array( 'problem' => 'This WordPress does not let itself be updated.' ) );
}
$objUpdater->run();
$arrDone = array();
foreach ( array( 'core', 'plugin', 'theme' ) as $strKind ) {
	foreach ( isset( $arrResults[ $strKind ] ) ? $arrResults[ $strKind ] : array() as $objOne ) {
		$strMark = xkiller_mark( $strKind, $objOne->item );
		$blnWell = $objOne->result && ! is_wp_error( $objOne->result );
		$arrDone[ $strMark ] = array(
			'name'    => 'core' === $strKind ? 'WordPress' : $objOne->name,
			'version' => 'core' === $strKind ? $objOne->item->current : $objOne->item->new_version,
			'well'    => $blnWell,
			'why'     => is_wp_error( $objOne->result ) ? $objOne->result->get_error_message() : '',
		);
	}
}
xkiller_say( array( 'done' => $arrDone, 'newer' => $arrBefore, 'version' => xkiller_version() ) );
