from generators import Chamber

if __name__ == '__main__':
    chamber = Chamber('S000138')

    chamber.set_power_status(1, 1)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    chamber.set_humidity(80)
    chamber.set_temperature(10)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    input('Press enter to continue')

    chamber.set_humidity(20)
    chamber.set_temperature(40)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    input('Press enter to continue')

    chamber.set_power_status(0, 0)