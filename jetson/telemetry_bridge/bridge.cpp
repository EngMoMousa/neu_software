#include "dji_vehicle.hpp"
#include "dji_linux_helpers.hpp"
#include <iostream>
#include <thread>
#include <chrono>

using namespace DJI::OSDK;

int main(int argc, char** argv)
{
    LinuxSetup linuxEnvironment(argc, argv);
    Vehicle* vehicle = linuxEnvironment.getVehicle();

    if (!vehicle)
    {
        std::cout << "{\"error\":\"connection_failed\"}" << std::endl;
        return -1;
    }

    // Verify subscription
    ACK::ErrorCode subscribeStatus = vehicle->subscribe->verify(1);

    if (ACK::getError(subscribeStatus) != ACK::SUCCESS)
    {
        std::cout << "{\"error\":\"subscription_failed\"}" << std::endl;
        return -1;
    }

    Telemetry::TopicName topicList[] = {Telemetry::TOPIC_BATTERY_INFO};

    vehicle->subscribe->initPackageFromTopicList(
        0,
        1,
        topicList,
        true,
	1
    );

    vehicle->subscribe->startPackage(0);

    while (true)
    {
        Telemetry::Battery battery =
            vehicle->subscribe->getValue<Telemetry::TOPIC_BATTERY_INFO>();

        std::cout << "{"
                  << "\"percentage\":" << battery.percentage << ","
                  << "\"voltage\":" << battery.voltage << ","
                  << "\"current\":" << battery.current
                  << "}" << std::endl;

        std::this_thread::sleep_for(std::chrono::seconds(1));
    }

    return 0;
}
