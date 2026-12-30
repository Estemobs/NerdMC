#!/bin/bash

# Working directory
WORKDIR="/home/minecraft"

# Name of the tmux session
SESSION_NAME="minecraft"

# Show the main menu
function show_menu() {
    echo "Main menu:"
    echo "1. Start the server"
    echo "2. Restart the server"
    echo "3. Open the server console"
    echo "4. Add a player to the whitelist"
    echo "5. Stop the server"
    echo "0. Quit"
    echo -n "Select an option: "
}

# Start the server
function start_server() {
    cd "$WORKDIR" || { echo "Could not open the folder $WORKDIR"; exit 1; }
    tmux new-session -d -s "$SESSION_NAME" "java -Xmx2G -Xms2G -jar server.jar nogui"
    echo "Minecraft server started in the tmux session '$SESSION_NAME'"
    back_to_menu
}

# Restart the server (two options)
function restart_server() {
    echo "Restart options:"
    echo "1. Restart now"
    echo "2. Restart in 1 minute"
    echo -n "Select an option: "
    read -r OPTION
    
    case $OPTION in
        1)
            restart_now
            ;;
        2)
            restart_in_one_minute
            ;;
        *)
            echo "Invalid option. Back to the main menu."
            back_to_menu
            ;;
    esac
}

# Restart now
function restart_now() {
    cd "$WORKDIR" || { echo "Could not open the folder $WORKDIR"; exit 1; }

    echo "Restarting now..."
    tmux send-keys -t "$SESSION_NAME" "/title @a title {\"text\":\"RESTARTING NOW\",\"color\":\"red\",\"bold\":true}" C-m
    tmux send-keys -t "$SESSION_NAME" "/execute as @a at @s run playsound minecraft:entity.ender_dragon.growl master @a" C-m
	
	# Wait 5 seconds so that players see the message
    sleep 5
	
    # Stop the server
    echo "Stopping the Minecraft server..."
    tmux send-keys -t "$SESSION_NAME" "stop" C-m
    
    # Wait until the server has fully stopped
    sleep 10
    
    # Restart the Minecraft server
    echo "Restarting the Minecraft server in the tmux session '$SESSION_NAME'..."
    tmux kill-session -t "$SESSION_NAME" 2>/dev/null
    tmux new-session -d -s "$SESSION_NAME" "java -Xmx2G -Xms2G -jar server.jar nogui"
    
    echo "Minecraft server restarted in the tmux session '$SESSION_NAME'"
    back_to_menu
}

# Restart in 1 minute, with a final countdown
function restart_in_one_minute() {
    cd "$WORKDIR" || { echo "Could not open the folder $WORKDIR"; exit 1; }

    echo "Restarting in 1 minute..."
    tmux send-keys -t "$SESSION_NAME" "/title @a title {\"text\":\"RESTARTING IN 1 MINUTE\",\"color\":\"yellow\",\"bold\":true}" C-m
	tmux send-keys -t "$SESSION_NAME" "/execute as @a at @s run playsound minecraft:entity.ender_dragon.growl master @a" C-m
    # Wait 55 seconds before the countdown
    sleep 55

    # 5-second countdown in the console with /say
    for i in {5..1}; do
        tmux send-keys -t "$SESSION_NAME" "/say §c§lRESTARTING IN $i SECONDS" C-m
        sleep 1
    done

    # Stop the server
    echo "Stopping the Minecraft server..."
    tmux send-keys -t "$SESSION_NAME" "stop" C-m

    # Wait until the server has fully stopped
    sleep 10
    
    # Restart the Minecraft server
    echo "Restarting the Minecraft server in the tmux session '$SESSION_NAME'..."
    tmux kill-session -t "$SESSION_NAME" 2>/dev/null
    tmux new-session -d -s "$SESSION_NAME" "java -Xmx2G -Xms2G -jar server.jar nogui"
    
    echo "Minecraft server restarted in the tmux session '$SESSION_NAME'"
    back_to_menu
}

# Check the session and offer to restart the server if it does not exist
function check_tmux_session() {
    if ! tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
        echo "The tmux session '$SESSION_NAME' does not exist. Make sure that the server is running."
        echo "Close every running Java process and restart the server? (yes/no)"
        read -r ANSWER
        if [[ "$ANSWER" == "yes" || "$ANSWER" == "oui" ]]; then
            echo "Closing the Java processes..."
            sudo killall java  # Closes every Java process
            restart_server
        else
            back_to_menu
        fi
    fi
}

# Open the server console in an interactive loop
function open_console() {
    check_tmux_session  # Checks that the session exists, otherwise offers to restart

    echo "Server console. Type 'quit' to go back to the main menu."

    while true; do
        echo -n "> "
        read -r COMMAND
        
        if [[ "$COMMAND" == "quit" ]]; then
            echo "Back to the main menu..."
            back_to_menu
            break
        fi
        
        # Send the command to the Minecraft server through tmux
        tmux send-keys -t "$SESSION_NAME" "$COMMAND" C-m
    done
}

# Add a player to the whitelist and announce it in the chat
function add_to_whitelist() {
    check_tmux_session  # Checks that the session exists, otherwise offers to restart
    cd "$WORKDIR" || { echo "Could not open the folder $WORKDIR"; exit 1; }

    echo -n "Name of the player to add to the whitelist: "
    read -r PLAYER_NAME

    # Check whether the player is already in the whitelist
    if tmux capture-pane -t "$SESSION_NAME" -pS -1000 | grep -q "$PLAYER_NAME"; then
        echo "Player '$PLAYER_NAME' is already in the whitelist."
        back_to_menu
    else
        # Add the player to the whitelist
        tmux send-keys -t "$SESSION_NAME" "/whitelist add $PLAYER_NAME" C-m
        echo "Player '$PLAYER_NAME' was added to the whitelist."
        
        # Reload the whitelist
        tmux send-keys -t "$SESSION_NAME" "/whitelist reload" C-m
		
        # Announce it in the chat, with colors
        tmux send-keys -t "$SESSION_NAME" "/say §aPlayer §e$PLAYER_NAME §awas added to the whitelist" C-m

        back_to_menu
    fi
}



# Stop the server
function stop_server() {
    check_tmux_session  # Checks that the session exists, otherwise offers to restart

    echo "Stopping the Minecraft server..."
    tmux send-keys -t "$SESSION_NAME" "stop" C-m

    # Wait until the server has fully stopped
    sleep 10

    # Optional: kill the tmux session if needed
    tmux kill-session -t "$SESSION_NAME" 2>/dev/null
    
    echo "Minecraft server stopped."
    back_to_menu
}

# Go back to the main menu
function back_to_menu() {
    echo
    echo "Press Enter to go back to the main menu..."
    read
    show_menu
    handle_option
}

# Handle the menu options
function handle_option() {
    read -r OPTION
    case $OPTION in
        1)
            start_server
            ;;
        2)
            restart_server
            ;;
        3)
            open_console
            ;;
        4)
            add_to_whitelist
            ;;
        5)
            stop_server
            ;;
        0)
            echo "Goodbye!"
            exit 0
            ;;
        *)
            echo "Invalid option, please try again."
            show_menu
            handle_option
            ;;
    esac
}

# Start the script
show_menu
handle_option
