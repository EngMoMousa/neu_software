package de.fh.drohne.bodenstation.signaling

import java.net.Inet4Address
import java.net.NetworkInterface

data class TabletNetworkAddresses(
    val tailscaleIp: String?,
    val wifiIp: String?,
    val allIpv4: List<String>
) {
    val preferredIp: String
        get() = tailscaleIp ?: wifiIp ?: allIpv4.firstOrNull() ?: "127.0.0.1"
}

object NetworkInfoHelper {
    /**
     * Discovers the tablet's Tailscale (100.64.0.0/10 CGNAT) and local WLAN IPv4 addresses
     * so the operator can see the exact GROUND_IP for the Jetson sender right on screen.
     */
    fun discoverAddresses(): TabletNetworkAddresses {
        var tailscale: String? = null
        var wifi: String? = null
        val all = mutableListOf<String>()

        try {
            val interfaces = NetworkInterface.getNetworkInterfaces() ?: return TabletNetworkAddresses(null, null, emptyList())
            while (interfaces.hasMoreElements()) {
                val iface = interfaces.nextElement()
                if (!iface.isUp || iface.isLoopback) continue
                val addrs = iface.inetAddresses
                while (addrs.hasMoreElements()) {
                    val addr = addrs.nextElement()
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        val ip = addr.hostAddress ?: continue
                        all.add(ip)
                        if (isTailscaleIp(ip)) {
                            tailscale = ip
                        } else if (iface.name.startsWith("wlan") || iface.name.startsWith("eth")) {
                            wifi = ip
                        }
                    }
                }
            }
        } catch (_: Exception) {
        }
        return TabletNetworkAddresses(tailscaleIp = tailscale, wifiIp = wifi, allIpv4 = all)
    }

    fun isTailscaleIp(ip: String): Boolean {
        val parts = ip.split(".")
        if (parts.size != 4) return false
        val first = parts[0].toIntOrNull() ?: return false
        val second = parts[1].toIntOrNull() ?: return false
        return first == 100 && second in 64..127
    }
}
